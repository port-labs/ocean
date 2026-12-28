import asyncio
import hashlib
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextvars import ContextVar
from http import HTTPStatus
from typing import Any

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.context.resource import resource
from port_ocean.exceptions.context import ResourceContextNotFoundError
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.helpers.retry import RetryConfig
from pydantic import ValidationError

from plain.exceptions import (
    PlainEntityNotFoundError,
    PlainGraphQLError,
    PlainHTTPError,
    PlainRateLimitError,
    PlainMutationError,
    missing_permission_names,
)
from plain.constants import (
    MAX_MUTATION_RETRY_WAIT_SECONDS,
    MUTATION_RATE_LIMIT_MAX_RETRIES,
    MUTATION_RETRY_FALLBACK_WAIT_SECONDS,
    TIMELINE_NESTED_PAGE_SIZE,
    WEBHOOK_EVENT_TYPES,
    WEBHOOK_NAME,
    WEBHOOK_PATH_SUFFIX,
    WEBHOOK_TARGET_VERSION,
)
from plain.queries import (
    CREATE_WEBHOOK_TARGET,
    DISCUSSION_MESSAGES,
    GET_ACCOUNT,
    GET_CUSTOMER,
    GET_DISCUSSION,
    GET_THREAD,
    GET_THREAD_WITH_LINKS,
    GET_TIMELINE_ENTRY,
    GET_MACHINE_USER,
    GET_USER,
    LIST_ACCOUNTS,
    LIST_CUSTOMERS,
    LIST_MACHINE_USERS,
    LIST_THREAD_IDS,
    LIST_THREAD_TIMELINES,
    LIST_THREADS,
    LIST_THREADS_WITH_LINKS,
    LIST_USERS,
    LIST_WEBHOOK_TARGETS,
    MY_PERMISSIONS,
    MY_WORKSPACE,
    THREAD_DISCUSSION_IDS,
    THREAD_DISCUSSION_STATUSES,
    THREAD_DISCUSSIONS,
    THREAD_TIMELINE,
    UPDATE_WEBHOOK_TARGET,
    GET_THREAD_CUSTOMER_ID,
    LIST_THREAD_FIELD_SCHEMAS,
)
from plain.models import ThreadDiscussion, ThreadFieldSchema, Workspace
from plain.rate_limit import parse_retry_after
from plain.rate_limit_wrapper import PlainRateLimitWrapper
from plain.utils import (
    edges_to_nodes,
    flatten_account,
    flatten_thread_links,
    get_nested,
    is_ai_discussion,
)


def _nested_connection(
    thread_id: str, connection: Any
) -> tuple[list[dict[str, Any]], str | None]:
    """Extract nodes and next cursor from a nested connection, validating structure."""
    if not isinstance(connection, dict):
        raise PlainGraphQLError(
            [{"message": f"Plain thread '{thread_id}' missing timelineEntries"}]
        )
    page_info = connection.get("pageInfo")
    if not isinstance(page_info, dict):
        raise PlainGraphQLError(
            [
                {
                    "message": f"Plain thread '{thread_id}' timelineEntries missing pageInfo"
                }
            ]
        )
    nodes = edges_to_nodes(connection)
    if page_info.get("hasNextPage"):
        end_cursor = page_info.get("endCursor")
        if not isinstance(end_cursor, str) or not end_cursor:
            raise PlainGraphQLError(
                [
                    {
                        "message": (
                            f"Plain thread '{thread_id}' reported nested "
                            "hasNextPage without endCursor"
                        )
                    }
                ]
            )
        return nodes, end_cursor
    return nodes, None


def _mutation_retry_wait(response: httpx.Response, retry: int) -> float:
    """Seconds to wait before resending a mutation that got a 429.

    Plain's ``retry-after`` when given, otherwise a doubling fallback (2s, 4s,
    8s). Capped at ``MAX_MUTATION_RETRY_WAIT_SECONDS``. ``acquire`` also waits for
    the shared pool's block.
    """
    retry_after = parse_retry_after(response.headers)
    if retry_after is not None:
        wait = retry_after
    else:
        wait = MUTATION_RETRY_FALLBACK_WAIT_SECONDS * 2 ** (retry - 1)
    return min(wait, MAX_MUTATION_RETRY_WAIT_SECONDS)


# Called before each resend of a rate-limited mutation with (wait, retry,
# max_retries), to report the wait on the action run.
MutationRetryCallback = Callable[[float, int, int], Awaitable[None]]
# How long a finishing run waits for its pending resend reports.
RETRY_REPORT_DRAIN_TIMEOUT_SECONDS = 5.0

# The workspace of an API key never changes, so it is fetched once per process.
_WORKSPACE_CACHE: dict[str, dict[str, Any]] = {}


class MutationRetryReporter:
    """Reports one action run's mutation resends in the background.

    Each report is a task, so a slow run-log call never delays the resend. The
    reporter keeps the tasks referenced, sends them in order (each waits for
    the one before it), and ``drain`` lets the run wait for them before it
    completes, so no retry log is sent after the run's final result. Reporting
    never fails the mutation.
    """

    def __init__(self, callback: MutationRetryCallback) -> None:
        self._callback = callback
        self._last: asyncio.Task[None] | None = None
        self.pending: set[asyncio.Task[None]] = set()

    def report(self, wait: float, retry: int) -> None:
        task = asyncio.create_task(self._send(self._last, wait, retry))
        self._last = task
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)

    async def _send(
        self, previous: asyncio.Task[None] | None, wait: float, retry: int
    ) -> None:
        if previous is not None:
            # Keep the run's logs in order. asyncio.wait, not await: a cancelled
            # previous report must not cancel this one.
            await asyncio.wait({previous})
        try:
            await self._callback(wait, retry, MUTATION_RATE_LIMIT_MAX_RETRIES)
        except Exception as error:
            logger.warning("Could not report the mutation retry: {}", error)

    async def drain(self) -> None:
        """Wait for pending reports; drop any still running after the timeout."""
        if not self.pending:
            return
        _, still_running = await asyncio.wait(
            set(self.pending), timeout=RETRY_REPORT_DRAIN_TIMEOUT_SECONDS
        )
        for task in still_running:
            task.cancel()
        if still_running:
            # Let the cancellations finish (briefly), so nothing new is sent
            # after the run.
            await asyncio.wait(still_running, timeout=1)


# The current action run's reporter. A context variable, so concurrent runs
# don't share it; unset outside an action run (resync, live events).
mutation_retry_listener: ContextVar[MutationRetryReporter | None] = ContextVar(
    "plain_mutation_retry_listener", default=None
)


class PlainClient:
    """Authenticated client for Plain's GraphQL API.

    ``api_token`` overrides the configured ``apiToken``; without it the client uses
    ``apiToken``.
    """

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
        *,
        api_token: str | None = None,
    ) -> None:
        config = ocean.integration_config
        self._api_token = str(api_token or config["api_token"])
        api_url = config.get("api_url")
        if not api_url:
            raise OceanAbortException(
                "Plain apiUrl is not configured. Set it in the integration config."
            )
        self._api_url = str(api_url).rstrip("/")
        self._user_agent = f"port-ocean-plain/{ocean.config.integration.identifier}"
        self.rate_limiter = PlainRateLimitWrapper()
        # The retry transport waits on the rate limiter before every attempt and
        # records the quota headers of every response, including errors.
        self._http_client = http_client or OceanAsyncClient(
            timeout=ocean.config.client_timeout,
            headers={"User-Agent": self._user_agent},
            retry_config=RetryConfig(rate_limiter=self.rate_limiter),
        )

    async def execute(
        self,
        query: str,
        variables: dict[str, Any] | None = None,
        operation_name: str | None = None,
        *,
        skip_retry: bool = False,
        retryable: bool = True,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"query": query, "variables": variables or {}}
        if operation_name is not None:
            body["operationName"] = operation_name

        logger.debug(
            "Executing Plain GraphQL operation {}", operation_name or "anonymous"
        )

        extensions: dict[str, Any] = {}
        if skip_retry:
            # Test connection/probe: fail fast on auth errors, don't retry
            extensions["skip_retry"] = True
        elif retryable:
            # Normal operations: GraphQL is POST-only; Ocean RetryTransport skips POST unless opted in
            extensions["retryable"] = True
        # Otherwise (non-idempotent mutations) the transport never retries the POST.

        # The retry transport calls the rate limiter only for requests it may
        # retry. Mutations and probes go straight through it, so wait on and
        # record the quota here for them, once per attempt. This mirrors core's
        # routing only while no OAuth retry callback is registered (Plain uses an
        # API key, so none is).
        transport_handles_rate_limit = retryable and not skip_retry
        async with self.rate_limiter:
            if transport_handles_rate_limit:
                response = await self._post(body, extensions)
            else:
                # Probes fail fast and report the 429; mutations wait and resend.
                response = await self._send_rate_limited(
                    body, extensions, retry_on_429=not skip_retry
                )
        if response.status_code >= 400:
            _abort_when_permission_is_missing(response.text)
            if response.status_code == HTTPStatus.TOO_MANY_REQUESTS:
                raise PlainRateLimitError(
                    response.status_code,
                    response.text,
                    retry_after=parse_retry_after(response.headers),
                )
            raise PlainHTTPError(response.status_code, response.text)

        try:
            payload = response.json()
        except ValueError as error:
            raise PlainGraphQLError(
                [{"message": "Plain returned a non-JSON response"}]
            ) from error

        if not isinstance(payload, dict):
            raise PlainGraphQLError(
                [{"message": "Plain returned a response that is not an object"}]
            )

        errors = payload.get("errors")
        if errors:
            if not isinstance(errors, list):
                errors = [{"message": str(errors)}]
            _abort_when_permission_is_missing(errors)
            raise PlainGraphQLError(errors)

        data = payload.get("data")
        if not isinstance(data, dict):
            raise PlainGraphQLError(
                [{"message": "Plain returned a response without data"}]
            )
        return data

    async def _post(
        self, body: dict[str, Any], extensions: dict[str, Any]
    ) -> httpx.Response:
        return await self._http_client.post(
            self._api_url,
            json=body,
            headers={
                "Authorization": f"Bearer {self._api_token}",
                "Content-Type": "application/json",
                "User-Agent": self._user_agent,
            },
            extensions=extensions,
        )

    async def _send_rate_limited(
        self,
        body: dict[str, Any],
        extensions: dict[str, Any],
        *,
        retry_on_429: bool,
    ) -> httpx.Response:
        """Send a request the retry transport won't retry, through the limiter.

        Plain rejects rate-limited requests before running them (standard
        gateway rate limiting), so with ``retry_on_429`` a 429 is resent after
        waiting, at most ``MUTATION_RATE_LIMIT_MAX_RETRIES`` times. Any other
        failure is returned as is: a mutation that hit a 5xx or a timeout may
        have run.
        """
        retries = 0
        while True:
            await self.rate_limiter.acquire()
            response = await self._post(body, extensions)
            # Recorded first, so a 429 also holds back the other pods.
            await self.rate_limiter.record_rate_limit_response(response)
            if (
                response.status_code != HTTPStatus.TOO_MANY_REQUESTS
                or not retry_on_429
                or retries >= MUTATION_RATE_LIMIT_MAX_RETRIES
            ):
                return response
            retries += 1
            wait = _mutation_retry_wait(response, retries)
            logger.warning(
                "Plain rate limited a mutation; resending in {:.1f}s (retry {} of {})",
                wait,
                retries,
                MUTATION_RATE_LIMIT_MAX_RETRIES,
            )
            # Report the wait in the background (only inside an action run),
            # so a slow run-log call can't delay the resend.
            reporter = mutation_retry_listener.get()
            if reporter is not None:
                reporter.report(wait, retries)
            await asyncio.sleep(wait)

    async def execute_mutation(
        self,
        mutation: str,
        input_payload: dict[str, Any],
        operation_name: str,
        result_key: str,
    ) -> dict[str, Any]:
        """Run a mutation and return its payload.

        It is resent only after a 429, after waiting (Plain rejects
        rate-limited requests before running them, as standard gateway rate
        limiting); any other failure is raised without resending.

        Raises ``PlainMutationError`` when the payload carries an ``error``.
        """
        data = await self.execute(
            mutation,
            {"input": input_payload},
            operation_name,
            retryable=False,
        )
        result = data.get(result_key)
        if not isinstance(result, dict):
            raise PlainGraphQLError(
                [{"message": f"Plain {operation_name} returned no '{result_key}'"}]
            )
        error = result.get("error")
        if error:
            raise PlainMutationError(
                error if isinstance(error, dict) else {"message": str(error)}
            )
        return result

    async def get_thread_field_schemas(self) -> dict[str, ThreadFieldSchema]:
        """Return every thread field schema in the workspace, keyed by field key."""
        schemas: dict[str, ThreadFieldSchema] = {}
        async for batch in self.paginate_connection(
            LIST_THREAD_FIELD_SCHEMAS,
            "ListThreadFieldSchemas",
            None,
            "data.threadFieldSchemas",
        ):
            for raw_schema in batch:
                try:
                    schema = ThreadFieldSchema.model_validate(raw_schema)
                except ValidationError:
                    continue
                schemas[schema.key] = schema
        return schemas

    async def get_thread_customer_id(self, thread_id: str) -> str:
        """Return the customer id of a thread; raises when the thread is missing."""
        data = await self.execute(
            GET_THREAD_CUSTOMER_ID,
            {"threadId": thread_id},
            "GetThreadCustomerId",
        )
        customer_id = get_nested(data, "thread.customer.id")
        if not isinstance(customer_id, str) or not customer_id:
            raise PlainGraphQLError(
                [{"message": f"Plain thread '{thread_id}' was not found"}]
            )
        return customer_id

    async def get_workspace(self) -> dict[str, Any] | None:
        """Return the workspace of the API key as ``{"id", "name"}``.

        A workspace never changes for a given API key, so it is fetched once per
        process. Failures are not cached and are not fatal: threads are then synced
        without a workspace.
        """
        token_hash = hashlib.sha256(self._api_token.encode()).hexdigest()
        cache_key = f"{self._api_url}|{token_hash}"
        if cache_key in _WORKSPACE_CACHE:
            return _WORKSPACE_CACHE[cache_key]
        try:
            data = await self.execute(MY_WORKSPACE, operation_name="MyWorkspace")
            workspace = Workspace.model_validate(data.get("myWorkspace"))
        except (
            PlainGraphQLError,
            PlainHTTPError,
            OceanAbortException,
            ValidationError,
        ) as error:
            logger.warning(
                "Could not fetch the Plain workspace, syncing without it: {}", error
            )
            return None
        result = workspace.model_dump()
        _WORKSPACE_CACHE[cache_key] = result
        return result

    async def get_my_permissions(self, *, skip_retry: bool = False) -> dict[str, bool]:
        """Return the permissions granted to the current Plain API key."""
        data = await self.execute(
            MY_PERMISSIONS, operation_name="MyPermissions", skip_retry=skip_retry
        )
        my_permissions = data.get("myPermissions")
        if not isinstance(my_permissions, dict):
            raise PlainGraphQLError(
                [{"message": "Plain myPermissions returned an unexpected response"}]
            )
        raw_permissions = my_permissions.get("permissions")
        if not isinstance(raw_permissions, list):
            raise PlainGraphQLError(
                [{"message": "Plain myPermissions returned no permissions list"}]
            )
        return {permission: True for permission in raw_permissions if permission}

    async def paginate_connection(
        self,
        query: str,
        operation_name: str,
        variables: dict[str, Any] | None,
        connection_path: str,
        *,
        after: str | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yield each page of nodes from a Relay connection.

        ``connection_path`` is relative to the GraphQL ``data`` object returned
        by ``execute``. A leading ``data.`` is accepted so callers can pass
        paths such as ``data.companies``.
        """
        lookup_path = _connection_lookup_path(connection_path)
        while True:
            page_variables = {
                **(variables or {}),
                "first": _page_size(),
                "after": after,
            }
            data = await self.execute(query, page_variables, operation_name)
            connection = get_nested(data, lookup_path)
            if not isinstance(connection, dict):
                raise PlainGraphQLError(
                    [
                        {
                            "message": (
                                f"Plain response is missing connection '{connection_path}'"
                            )
                        }
                    ]
                )

            page_info = connection.get("pageInfo")
            if not isinstance(page_info, dict):
                raise PlainGraphQLError(
                    [
                        {
                            "message": (
                                f"Plain connection '{connection_path}' is missing pageInfo"
                            )
                        }
                    ]
                )

            yield edges_to_nodes(connection)
            if not page_info.get("hasNextPage"):
                return

            end_cursor = page_info.get("endCursor")
            if not isinstance(end_cursor, str) or not end_cursor:
                raise PlainGraphQLError(
                    [{"message": ("Plain reported another page without an endCursor")}]
                )
            after = end_cursor

    async def get_accounts(self) -> AsyncGenerator[list[dict[str, Any]], None]:
        sources, field_ids = _account_selector_options()
        variables = {"filters": {"sources": sources}} if sources else None
        async for batch in self.paginate_connection(
            LIST_ACCOUNTS,
            "ListAccounts",
            variables,
            "data.accounts",
        ):
            yield [flatten_account(account, field_ids) for account in batch]

    async def get_users(self) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for batch in self.paginate_connection(
            LIST_USERS,
            "ListUsers",
            None,
            "data.users",
        ):
            yield batch

    async def get_machine_users(
        self, *, exclude_deleted: bool = False
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for batch in self.paginate_connection(
            LIST_MACHINE_USERS,
            "ListMachineUsers",
            None,
            "data.machineUsers",
        ):
            if exclude_deleted:
                batch = [user for user in batch if not user.get("isDeleted")]
                if not batch:
                    continue
            yield batch

    async def get_customers(self) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for batch in self.paginate_connection(
            LIST_CUSTOMERS,
            "ListCustomers",
            None,
            "data.customers",
        ):
            yield batch

    async def get_threads(
        self, statuses: list[str] | None = None, include_links: bool = False
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for batch in self.paginate_connection(
            LIST_THREADS_WITH_LINKS if include_links else LIST_THREADS,
            "ListThreads",
            self._thread_list_variables(statuses),
            "data.threads",
        ):
            if include_links:
                batch = [flatten_thread_links(thread) for thread in batch]
            workspace = await self.get_workspace()
            yield [{**thread, "workspace": workspace} for thread in batch]

    async def get_thread_ids(
        self, statuses: list[str] | None = None
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for batch in self.paginate_connection(
            LIST_THREAD_IDS,
            "ListThreadIds",
            self._thread_list_variables(statuses),
            "data.threads",
        ):
            yield batch

    async def get_thread_messages(
        self, statuses: list[str] | None = None
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        variables = {
            **self._thread_list_variables(statuses),
            "timelineFirst": TIMELINE_NESTED_PAGE_SIZE,
        }
        follow_up_queue: list[tuple[str, str]] = []
        async for batch in self.paginate_connection(
            LIST_THREAD_TIMELINES,
            "ListThreadTimelines",
            variables,
            "data.threads",
        ):
            for thread in batch:
                thread_id = thread.get("id")
                if not isinstance(thread_id, str) or not thread_id:
                    continue
                timeline_connection = thread.get("timelineEntries")
                entries, next_cursor = _nested_connection(
                    thread_id, timeline_connection
                )
                filtered = [entry for entry in entries if _has_message_text(entry)]
                if next_cursor:
                    follow_up_queue.append((thread_id, next_cursor))
                if filtered:
                    yield filtered
        for thread_id, cursor in follow_up_queue:
            async for messages in self._timeline_pages(thread_id, after=cursor):
                if messages:
                    yield messages

    async def get_discussions(
        self,
        statuses: list[str] | None = None,
        *,
        exclude_ai_discussions: bool = False,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for thread_ids in self._thread_id_chunks(statuses):
            async for discussions in self._discussions_for_threads(
                THREAD_DISCUSSIONS, "ThreadDiscussions", thread_ids
            ):
                if exclude_ai_discussions:
                    discussions = [
                        discussion
                        for discussion in discussions
                        if not is_ai_discussion(discussion)
                    ]
                if discussions:
                    yield discussions

    async def get_open_slack_discussions(
        self, thread_id: str
    ) -> list[ThreadDiscussion]:
        """Return the thread's open Slack discussions, oldest first."""
        discussions: list[ThreadDiscussion] = []
        async for batch in self._discussions_for_threads(
            THREAD_DISCUSSION_STATUSES, "ThreadDiscussionStatuses", [thread_id]
        ):
            for raw in batch:
                try:
                    discussion = ThreadDiscussion.model_validate(raw)
                except ValidationError as error:
                    logger.warning(
                        "Skipping a Plain discussion with an unexpected payload on "
                        "thread {}: {}",
                        thread_id,
                        error,
                    )
                    continue
                if discussion.is_open_slack:
                    discussions.append(discussion)
        return discussions

    async def get_discussion_messages(
        self,
        statuses: list[str] | None = None,
        *,
        exclude_ai_discussions: bool = False,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for thread_ids in self._thread_id_chunks(statuses):
            async for discussions in self._discussions_for_threads(
                THREAD_DISCUSSION_IDS, "ThreadDiscussionIds", thread_ids
            ):
                for discussion in discussions:
                    if exclude_ai_discussions and is_ai_discussion(discussion):
                        continue
                    discussion_id = _entity_id(discussion)
                    if discussion_id is None:
                        continue
                    thread_id = discussion.get("threadId")
                    if not isinstance(thread_id, str) or not thread_id:
                        continue
                    async for messages in self._discussion_message_pages(discussion_id):
                        stamped = [
                            {**message, "threadId": thread_id} for message in messages
                        ]
                        if stamped:
                            yield stamped

    def _thread_list_variables(self, statuses: list[str] | None) -> dict[str, Any]:
        if not statuses:
            return {}
        return {"filters": {"statuses": statuses}}

    async def _thread_id_chunks(
        self, statuses: list[str] | None = None
    ) -> AsyncGenerator[list[str], None]:
        """Yield chunks of thread IDs of size up to _page_size()."""
        chunk: list[str] = []
        chunk_size = _page_size()
        async for batch in self.get_thread_ids(statuses):
            for thread in batch:
                thread_id = _entity_id(thread)
                if thread_id is None:
                    continue
                chunk.append(thread_id)
                if len(chunk) >= chunk_size:
                    yield chunk
                    chunk = []
        if chunk:
            yield chunk

    async def _discussions_for_threads(
        self,
        query: str,
        operation_name: str,
        thread_ids: list[str],
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Fetch discussions for a chunk of thread IDs, keeping only matching threadIds."""
        if not thread_ids:
            return
        thread_id_set = set(thread_ids)
        async for batch in self.paginate_connection(
            query,
            operation_name,
            {"threadIds": thread_ids},
            "discussions",
        ):
            filtered = [
                discussion
                for discussion in batch
                if discussion.get("threadId") in thread_id_set
            ]
            if filtered:
                yield filtered

    async def _timeline_pages(
        self, thread_id: str, *, after: str | None = None
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        try:
            async for batch in self.paginate_connection(
                THREAD_TIMELINE,
                "ThreadTimeline",
                {"threadId": thread_id},
                "thread.timelineEntries",
                after=after,
            ):
                yield [entry for entry in batch if _has_message_text(entry)]
        except PlainGraphQLError as error:
            if "missing connection" in str(error):
                raise PlainGraphQLError(
                    [{"message": f"Plain thread '{thread_id}' was not found"}]
                ) from error
            raise

    async def _discussion_message_pages(
        self, discussion_id: str
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        try:
            async for batch in self.paginate_connection(
                DISCUSSION_MESSAGES,
                "DiscussionMessages",
                {"discussionId": discussion_id},
                "discussion.messages",
            ):
                yield batch
        except PlainGraphQLError as error:
            if "missing connection" in str(error):
                raise PlainGraphQLError(
                    [{"message": f"Plain discussion '{discussion_id}' was not found"}]
                ) from error
            raise

    async def get_account(
        self, account_id: str, field_ids: list[str] | None = None
    ) -> dict[str, Any]:
        account = await self._get_single_entity(
            GET_ACCOUNT,
            {"accountId": account_id},
            "GetAccount",
            "account",
            account_id,
            "account",
        )
        return flatten_account(account, field_ids)

    async def get_user(self, user_id: str) -> dict[str, Any]:
        return await self._get_single_entity(
            GET_USER,
            {"userId": user_id},
            "GetUser",
            "user",
            user_id,
            "user",
        )

    async def get_machine_user(self, machine_user_id: str) -> dict[str, Any]:
        return await self._get_single_entity(
            GET_MACHINE_USER,
            {"machineUserId": machine_user_id},
            "GetMachineUser",
            "machineUser",
            machine_user_id,
            "machine user",
        )

    async def get_customer(self, customer_id: str) -> dict[str, Any]:
        return await self._get_single_entity(
            GET_CUSTOMER,
            {"customerId": customer_id},
            "GetCustomer",
            "customer",
            customer_id,
            "customer",
        )

    async def get_thread(
        self, thread_id: str, include_links: bool = False
    ) -> dict[str, Any]:
        thread = await self._get_single_entity(
            GET_THREAD_WITH_LINKS if include_links else GET_THREAD,
            {"threadId": thread_id},
            "GetThread",
            "thread",
            thread_id,
            "thread",
        )
        if include_links:
            thread = flatten_thread_links(thread)
        return {**thread, "workspace": await self.get_workspace()}

    async def get_discussion(self, discussion_id: str) -> dict[str, Any]:
        return await self._get_single_entity(
            GET_DISCUSSION,
            {"discussionId": discussion_id},
            "GetDiscussion",
            "discussion",
            discussion_id,
            "discussion",
        )

    async def get_timeline_entry(
        self, customer_id: str, timeline_entry_id: str
    ) -> dict[str, Any]:
        data = await self.execute(
            GET_TIMELINE_ENTRY,
            {
                "customerId": customer_id,
                "timelineEntryId": timeline_entry_id,
            },
            "GetTimelineEntry",
        )
        entry = data.get("timelineEntry")
        if not isinstance(entry, dict):
            raise PlainGraphQLError(
                [
                    {
                        "message": (
                            f"Plain timeline entry '{timeline_entry_id}' was not found"
                        )
                    }
                ]
            )
        if not _has_message_text(entry):
            raise PlainGraphQLError(
                [
                    {
                        "message": (
                            f"Plain timeline entry '{timeline_entry_id}' has no message text"
                        )
                    }
                ]
            )
        return entry

    async def get_discussion_message(
        self, discussion_id: str, message_id: str, thread_id: str | None = None
    ) -> dict[str, Any]:
        resolved_thread_id = thread_id
        if resolved_thread_id is None:
            discussion = await self.get_discussion(discussion_id)
            raw_thread_id = discussion.get("threadId")
            if isinstance(raw_thread_id, str) and raw_thread_id:
                resolved_thread_id = raw_thread_id

        async for messages in self._discussion_message_pages(discussion_id):
            for message in messages:
                if message.get("id") == message_id:
                    stamped = dict(message)
                    if resolved_thread_id:
                        stamped["threadId"] = resolved_thread_id
                    return stamped

        raise PlainGraphQLError(
            [
                {
                    "message": (
                        f"Plain discussion message '{message_id}' was not found "
                        f"in discussion '{discussion_id}'"
                    )
                }
            ]
        )

    async def ensure_webhook_target(self, app_host: str) -> None:
        target_url = f"{app_host.rstrip('/')}{WEBHOOK_PATH_SUFFIX}"
        description = f"{ocean.config.integration.identifier}-{WEBHOOK_NAME}"
        subscriptions = [{"eventType": event} for event in WEBHOOK_EVENT_TYPES]

        async for targets in self.paginate_connection(
            LIST_WEBHOOK_TARGETS,
            "ListWebhookTargets",
            None,
            "data.webhookTargets",
        ):
            for target in targets:
                if target.get("url") == target_url:
                    await self._update_webhook_target(
                        str(target["id"]),
                        subscriptions,
                    )
                    logger.info(
                        "Updated existing Plain webhook target for {}", target_url
                    )
                    return

        await self._create_webhook_target(target_url, description, subscriptions)
        logger.info("Created Plain webhook target for {}", target_url)

    async def _create_webhook_target(
        self,
        url: str,
        description: str,
        subscriptions: list[dict[str, str]],
    ) -> None:
        data = await self.execute(
            CREATE_WEBHOOK_TARGET,
            {
                "input": {
                    "url": url,
                    "description": description,
                    "isEnabled": True,
                    "version": WEBHOOK_TARGET_VERSION,
                    "eventSubscriptions": subscriptions,
                }
            },
            "CreateWebhookTarget",
        )
        _raise_on_mutation_error(data.get("createWebhookTarget"), "createWebhookTarget")

    async def _update_webhook_target(
        self,
        webhook_target_id: str,
        subscriptions: list[dict[str, str]],
    ) -> None:
        data = await self.execute(
            UPDATE_WEBHOOK_TARGET,
            {
                "input": {
                    "webhookTargetId": webhook_target_id,
                    "isEnabled": {"value": True},
                    "version": {"value": WEBHOOK_TARGET_VERSION},
                    "eventSubscriptions": subscriptions,
                }
            },
            "UpdateWebhookTarget",
        )
        _raise_on_mutation_error(data.get("updateWebhookTarget"), "updateWebhookTarget")

    async def _get_single_entity(
        self,
        query: str,
        variables: dict[str, Any],
        operation_name: str,
        field: str,
        entity_id: str,
        label: str,
    ) -> dict[str, Any]:
        data = await self.execute(query, variables, operation_name)
        entity = data.get(field)
        if not isinstance(entity, dict):
            raise PlainEntityNotFoundError(label, entity_id)
        return entity


def _raise_on_mutation_error(result: Any, mutation: str) -> None:
    if not isinstance(result, dict):
        raise PlainGraphQLError(
            [{"message": f"Plain {mutation} returned an unexpected response"}]
        )
    error = result.get("error")
    if isinstance(error, dict) and error.get("message"):
        raise PlainGraphQLError([error])


def _abort_when_permission_is_missing(payload: Any) -> None:
    permissions = missing_permission_names(payload)
    if not permissions:
        return
    quoted = ", ".join(f'"{name}"' for name in permissions)
    noun = "permission" if len(permissions) == 1 else "permissions"
    try:
        kind = resource.kind
    except ResourceContextNotFoundError:
        message = f"The Plain API key is missing the {quoted} {noun}"
    else:
        message = (
            f"Failed to sync kind '{kind}': the Plain API key is missing "
            f"the {quoted} {noun}"
        )
    logger.error(message)
    raise OceanAbortException(message)


def _entity_id(entity: dict[str, Any]) -> str | None:
    entity_id = entity.get("id")
    if isinstance(entity_id, str) and entity_id:
        return entity_id
    return None


def _has_message_text(entry: dict[str, Any]) -> bool:
    text = entry.get("llmText")
    return isinstance(text, str) and bool(text.strip())


def _page_size() -> int:
    """Page size from the current kind selector, or 100 outside resource context."""
    try:
        return int(getattr(resource.resource_config.selector, "page_size", 100))
    except ResourceContextNotFoundError:
        return 100


def _account_selector_options() -> tuple[list[str] | None, list[str] | None]:
    """``sources`` and ``fieldIds`` from the account selector, if in resource context."""
    try:
        selector = resource.resource_config.selector
    except ResourceContextNotFoundError:
        return None, None
    return getattr(selector, "sources", None), getattr(selector, "field_ids", None)


def _connection_lookup_path(connection_path: str) -> str:
    if connection_path.startswith("data."):
        return connection_path.removeprefix("data.")
    return connection_path
