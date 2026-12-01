import asyncio
from collections.abc import Iterator
from typing import Any

from loguru import logger
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from port_ocean.consumers.redis_client import RedisClient

_REDIS_CONNECTION_ERRORS = (
    RedisConnectionError,
    RedisTimeoutError,
    asyncio.TimeoutError,
    ConnectionError,
    OSError,
)
_REDIS_TIMEOUT_ERRORS = (
    RedisTimeoutError,
    asyncio.TimeoutError,
    TimeoutError,
)


def is_redis_connection_error(error: BaseException) -> bool:
    """Return True when the error indicates Redis is unreachable or disconnected."""
    return isinstance(error, _REDIS_CONNECTION_ERRORS)


def is_redis_timeout_error(error: BaseException) -> bool:
    """Return True when Redis (or the socket) timed out waiting for a response.

    Timeouts are a subset of ``is_redis_connection_error``. A stale socket is
    worth one retry; a timeout during a stampede is not, because retrying
    piles on.
    """
    return isinstance(error, _REDIS_TIMEOUT_ERRORS)


def describe_exception(error: BaseException) -> str:
    """``Type: message``, using ``repr`` when ``str(error)`` is empty.

    ``TimeoutError()`` and ``ConnectionError()`` stringify to ``""``, which is
    what production was storing in the log ``error`` field.
    """
    message = str(error).strip() or repr(error)
    return f"{type(error).__name__}: {message}"


def iter_xreadgroup_streams(response: Any) -> Iterator[tuple[Any, list[Any]]]:
    """Yield ``(stream, messages)`` from an XREADGROUP reply.

    redis-py 8 keeps the legacy list shape by default
    (``[[stream, [(id, fields), ...]]]``). Unified responses
    (``legacy_responses=False``) return a dict keyed by stream. Both are
    accepted so a protocol or response-shape change does not break the read
    loop.
    """
    if not response:
        return

    streams = response.items() if isinstance(response, dict) else response
    for stream_name, messages in streams:
        yield stream_name, list(messages or [])


def is_missing_stream_or_group_error(error: Exception) -> bool:
    """Return True when Redis reports a missing stream key or consumer group."""
    if not isinstance(error, ResponseError):
        return False

    return "NOGROUP" in str(error).upper()


async def ensure_consumer_group(
    redis: RedisClient,
    *,
    stream_key: str,
    consumer_group: str,
    stream_ttl_seconds: int | None = None,
) -> None:
    """Create the stream and consumer group if they do not exist."""
    stream_existed = bool(await redis.exists(stream_key))
    # When the stream already exists, start from the beginning so messages
    # published before the consumer group was created are not skipped.
    group_start_id = "0" if stream_existed else "$"
    consumer_group_created = False
    try:
        await redis.xgroup_create(
            stream_key,
            consumer_group,
            id=group_start_id,
            mkstream=True,
        )
        consumer_group_created = True
    except ResponseError as error:
        if "BUSYGROUP" not in str(error):
            raise

    if consumer_group_created and not stream_existed and stream_ttl_seconds is not None:
        await redis.expire(stream_key, stream_ttl_seconds)
        logger.info(
            "Set TTL on newly created Redis stream",
            stream_key=stream_key,
            stream_ttl_seconds=stream_ttl_seconds,
        )


async def cleanup_idle_consumers_from_group(
    redis: RedisClient,
    *,
    stream_key: str,
    consumer_group: str,
    idle_threshold_ms: int,
    protected_consumer_names: frozenset[str],
) -> int:
    """Remove consumers idle beyond the threshold that have no pending messages."""
    try:
        consumers_info = await redis.xinfo_consumers(stream_key, consumer_group)
    except ResponseError as error:
        if not is_missing_stream_or_group_error(error):
            raise
        logger.warning(
            "Redis stream or consumer group missing during idle consumer cleanup",
            stream_key=stream_key,
            consumer_group=consumer_group,
            error=str(error),
        )
        return 0

    removed_count = 0
    for consumer in consumers_info:
        name = str(consumer["name"])
        pending = int(consumer["pending"])
        idle = int(consumer["idle"])

        if name in protected_consumer_names or pending > 0 or idle < idle_threshold_ms:
            continue

        await redis.xgroup_delconsumer(
            stream_key,
            consumer_group,
            name,
        )
        removed_count += 1
        logger.info(
            "Removed idle Redis stream consumer from group",
            stream_key=stream_key,
            consumer_group=consumer_group,
            consumer_name=name,
            idle_ms=idle,
        )

    if removed_count:
        logger.info(
            "Idle Redis stream consumer cleanup complete",
            stream_key=stream_key,
            consumer_group=consumer_group,
            removed_count=removed_count,
        )

    return removed_count


ACK_AND_FINALIZE_STREAM_ENTRY_SCRIPT = """
redis.call('XACK', KEYS[1], ARGV[1], ARGV[2])
return redis.call('XDEL', KEYS[1], ARGV[2])
"""

REQUEUE_STREAM_ENTRY_SCRIPT = """
redis.call('XADD', KEYS[1], '*', unpack(ARGV, 3))
redis.call('XACK', KEYS[1], ARGV[1], ARGV[2])
return redis.call('XDEL', KEYS[1], ARGV[2])
"""


async def _eval_lua_script(
    redis: RedisClient,
    script: str,
    keys: list[str],
    args: list[str],
) -> Any:
    """Run a Lua script on Redis so multiple commands execute atomically.

    Stream ack/finalize and requeue paths issue several commands (e.g. XACK + XDEL).
    Redis runs each EVAL script as a single atomic unit, so partial updates cannot
    leave entries half-processed if another client or failure interleaves.
    """
    return await redis.eval(script, len(keys), *keys, *args)


async def ack_and_finalize_stream_entry(
    redis: RedisClient,
    *,
    stream_key: str,
    consumer_group: str,
    message_id: str,
) -> None:
    """Atomically ack a stream entry and delete it using a Lua script."""
    try:
        await _eval_lua_script(
            redis,
            ACK_AND_FINALIZE_STREAM_ENTRY_SCRIPT,
            [stream_key],
            [consumer_group, message_id],
        )
    except ResponseError as error:
        if not is_missing_stream_or_group_error(error):
            raise
        logger.warning(
            "Redis stream or consumer group missing during ack finalize",
            stream_key=stream_key,
            consumer_group=consumer_group,
            message_id=message_id,
            error=str(error),
        )


async def requeue_stream_entry(
    redis: RedisClient,
    *,
    stream_key: str,
    consumer_group: str,
    message_id: str,
    fields: dict[str, str],
) -> None:
    """Atomically re-enqueue a stream entry and finalize the original via Lua."""
    field_items: list[str] = []
    for key, value in fields.items():
        field_items.extend((key, value))

    await _eval_lua_script(
        redis,
        REQUEUE_STREAM_ENTRY_SCRIPT,
        [stream_key],
        [consumer_group, message_id, *field_items],
    )
