import functools
import hashlib
import base64
import asyncio
from weakref import WeakValueDictionary
from typing import Any
from collections.abc import Callable, AsyncIterator, Awaitable
from port_ocean.cache.errors import FailedToReadCacheError, FailedToWriteCacheError
from port_ocean.context.ocean import ocean
from loguru import logger

AsyncIteratorCallable = Callable[..., AsyncIterator[list[Any]]]
AsyncCallable = Callable[..., Awaitable[Any]]

_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
_key_locks_guard = asyncio.Lock()


def sanitize_identifier(name: str) -> str:
    """
    Sanitize a function identifier so it is safe for all cache backends:
    - Replace non-alphanumeric character with "_".
    - Convert to lowercase for consistency.
    """
    return (
        name.replace(".", "_")
        .replace("-", "_")
        .replace(" ", "_")
        .replace("<", "_")
        .replace(">", "_")
        .lower()
    )


def hash_func(func: Callable[..., Any], *args: Any, **kwargs: Any) -> str:
    """
    Generate a backend-safe cache key.

    - Drops first arg if it's instance/class methods.
    - Keeps all args for static/free functions.
    - Key = sanitized module+qualname + short hash of args/kwargs.
    """

    if args and hasattr(args[0], func.__name__):
        filtered_args = args[1:]
    else:
        filtered_args = args

    arg_string = repr(filtered_args)
    kwarg_string = repr(sorted(kwargs.items()))
    concatenated = arg_string + kwarg_string

    # Short hash
    digest = hashlib.sha256(concatenated.encode()).digest()[:8]
    short_hash = base64.urlsafe_b64encode(digest).decode("ascii")
    short_hash = short_hash.rstrip("=").replace("-", "_").replace("+", "_")

    # Unique function identifier
    func_id = f"{func.__module__}_{func.__qualname__}"
    safe_func_id = sanitize_identifier(func_id)

    return f"{safe_func_id}_{short_hash}"


def cache_iterator_result() -> Callable[[AsyncIteratorCallable], AsyncIteratorCallable]:
    """
    This decorator caches the results of an async iterator function. It checks if the result is already in the cache
    and if not, it fetches the all the data and caches it at the end of the iteration.

    The cache will be stored in the scope of the running event and will be removed when the event is finished.
    If a database is configured, the cache will also be stored in the database.

    For example, you can use this to cache data coming back from the third-party API to avoid making the same request
    multiple times for each kind.

    The caching mechanism also detects changes in parameters.
    If a function is called with different parameter values, it will be stored in different hash keys for each unique call.

    Concurrency is handled by using asyncio locks to prevent race conditions when multiple tasks try to access the same cache key.

    Usage:
    ```python
    @cache_iterator_result()
    async def my_async_iterator_function():
        # Your code here
    ```
    """

    def decorator(func: AsyncIteratorCallable) -> AsyncIteratorCallable:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            cache_key = hash_func(func, *args, **kwargs)

            try:
                if cache := await ocean.app.cache_provider.get(cache_key):
                    for chunk in cache:
                        yield chunk
                    return
            except FailedToReadCacheError as e:
                logger.warning(f"Failed to read cache for {cache_key}: {str(e)}")

            async with _key_locks_guard:
                lock = _locks.setdefault(cache_key, asyncio.Lock())

            async with lock:
                try:
                    # Check cache again before writing because another task may have
                    # populated the cache while we were waiting for lock.
                    if cache := await ocean.app.cache_provider.get(cache_key):
                        for chunk in cache:
                            yield chunk
                        return
                except FailedToReadCacheError as e:
                    logger.debug(f"Failed to read cache for {cache_key}: {str(e)}")

                cached_results = list()
                async for result in func(*args, **kwargs):
                    cached_results.append(result)
                    yield result

                try:
                    await ocean.app.cache_provider.set(
                        cache_key,
                        cached_results,
                    )
                except FailedToWriteCacheError as e:
                    logger.warning(f"Failed to write cache for {cache_key}: {str(e)}")
            return

        return wrapper

    return decorator


def cache_coroutine_result(
    cache_keys: list[str] | None = None,
) -> Callable[[AsyncCallable], AsyncCallable]:
    """Coroutine version of `cache_iterator_result` from port_ocean.utils.cache

    Decorator that caches the result of a coroutine function.
    It checks if the result is already in the cache, and if not,
    fetches the result, caches it, and returns the cached value.

    The cache is stored in the scope of the running event and is
    removed when the event is finished.
    If a database is configured, the cache will also be stored in the database.

    Concurrency is handled by using asyncio locks to prevent race conditions when multiple tasks try to access the same cache key.

    Usage:
    ```python
    @cache_coroutine_result()
    async def my_coroutine_function():
        # Your code here
    ```

    :param cache_keys: If defined, a list of cache keys that must be present as an object in the kwargs under the key
        "cache_keys" in order to use the cache. This allows us to inject extra context that is relevant to the caching
        mechanism, but not to the actual function call.
    """

    def decorator(func: AsyncCallable) -> AsyncCallable:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            received_cached_keys = kwargs.pop("cache_keys", {})
            if cache_keys:
                if any(key not in received_cached_keys for key in cache_keys):
                    logger.warning(
                        "Missing cache keys, cache will be skipped",
                        extra={
                            "expected_cache_keys": cache_keys,
                            "received_cached_keys": received_cached_keys,
                            "function_name": func.__name__,
                        },
                    )
                    return await func(*args, **kwargs)

            cache_key = hash_func(func, *args, **received_cached_keys, **kwargs)

            try:
                if cache := await ocean.app.cache_provider.get(cache_key):
                    return cache
            except FailedToReadCacheError as e:
                logger.warning(f"Failed to read cache for {cache_key}: {str(e)}")

            async with _key_locks_guard:
                lock = _locks.setdefault(cache_key, asyncio.Lock())

            async with lock:
                try:
                    if cache := await ocean.app.cache_provider.get(cache_key):
                        return cache
                except FailedToReadCacheError as e:
                    logger.debug(f"Failed to read cache for {cache_key}: {str(e)}")

                result = await func(*args, **kwargs)
                try:
                    await ocean.app.cache_provider.set(
                        cache_key,
                        result,
                    )
                except FailedToWriteCacheError as e:
                    logger.warning(f"Failed to write cache for {cache_key}: {str(e)}")
            return result

        return wrapper

    return decorator
