import re
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from port_ocean.context.resource import resource_context
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.exceptions.core import OceanAbortException

from integration import ThreadResourceConfig
from main import on_resync_threads
from plain.exceptions import PlainGraphQLError, PlainHTTPError
from plain.queries import (
    GET_THREAD,
    GET_THREAD_WITH_LINKS,
    LIST_THREADS,
    LIST_THREADS_WITH_LINKS,
    MY_WORKSPACE,
)
from tests.kind_helpers import (
    collect_pages,
    exporter_kinds,
    make_client,
    node_selection,
)


def test_list_threads_query_includes_relations_labels_and_fields() -> None:
    selection = node_selection(LIST_THREADS)

    assert "customer" in selection
    assert "account" in selection
    assert "tier" in selection
    assert "assignedTo" in selection
    assert "__typename" in selection
    assert "... on User" in selection
    assert "labels" in selection
    assert "threadFields" in selection
    assert "filters: $filters" in LIST_THREADS
    assert "hasNextPage" in LIST_THREADS


def test_thread_fields_selection_includes_every_value_field() -> None:
    for query in (LIST_THREADS, GET_THREAD):
        normalized = " ".join(query.split())
        expected_fields = (
            "threadFields { id key type stringValue booleanValue numberValue "
            "dateValue { iso8601 } }"
        )
        assert expected_fields in normalized


def test_thread_queries_select_status_detail() -> None:
    for query in (LIST_THREADS, GET_THREAD):
        normalized = " ".join(query.split())
        assert "statusChangedAt { iso8601 }" in normalized
        assert "statusDetail { __typename }" in normalized
        assert "firstOutboundMessageInfo { timestamp { iso8601 } }" in normalized


def test_thread_kind_is_registered_in_spec() -> None:
    assert "thread" in exporter_kinds()


async def test_get_threads_yields_pages_with_assignee_typename() -> None:
    client = make_client()
    seen: dict[str, Any] = {}

    async def paginate_connection(
        query: str,
        operation_name: str,
        variables: dict[str, Any] | None,
        connection_path: str,
        *,
        after: str | None = None,
    ) -> Any:
        seen["query"] = query
        seen["operation_name"] = operation_name
        seen["variables"] = variables
        seen["connection_path"] = connection_path
        yield [
            {
                "id": "th_1",
                "title": "Login help",
                "assignedTo": {"__typename": "User", "id": "us_1"},
            }
        ]

    client.paginate_connection = paginate_connection  # type: ignore[method-assign]
    batches = await collect_pages(client.get_threads())

    assert seen["query"] is LIST_THREADS
    assert seen["operation_name"] == "ListThreads"
    assert seen["connection_path"] == "data.threads"
    assert seen["variables"] == {}
    assert batches[0][0]["assignedTo"]["__typename"] == "User"


async def test_get_threads_passes_status_filter() -> None:
    client = make_client()
    seen: dict[str, Any] = {}

    async def paginate_connection(
        query: str,
        operation_name: str,
        variables: dict[str, Any] | None,
        connection_path: str,
        *,
        after: str | None = None,
    ) -> Any:
        seen["variables"] = variables
        yield []

    client.paginate_connection = paginate_connection  # type: ignore[method-assign]
    await collect_pages(client.get_threads(["TODO", "DONE"]))

    assert seen["variables"] == {"filters": {"statuses": ["TODO", "DONE"]}}


def _thread_resource(
    exclude_done_threads: bool,
    thread_statuses: list[str] | None = None,
) -> ThreadResourceConfig:
    selector: dict[str, Any] = {
        "query": "true",
        "excludeDoneThreads": exclude_done_threads,
    }
    if thread_statuses is not None:
        selector["threadStatuses"] = thread_statuses
    config = ThreadResourceConfig.parse_obj(
        {
            "kind": "thread",
            "selector": selector,
            "port": {
                "entity": {
                    "mappings": {
                        "identifier": ".id",
                        "blueprint": '"plainThread"',
                    }
                }
            },
        }
    )
    assert isinstance(config, ThreadResourceConfig)
    return config


async def test_resync_threads_yields_batches() -> None:
    expected = [
        [
            {
                "id": "th_1",
                "assignedTo": {"__typename": "MachineUser", "id": "mu_1"},
            }
        ]
    ]
    seen: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
            pass

        async def get_threads(
            self, statuses: list[str] | None = None, include_links: bool = False
        ) -> Any:
            seen["statuses"] = statuses
            for batch in expected:
                yield batch

    with patch("main.PlainClient", FakeClient):
        assert on_resync_threads is not None
        async with resource_context(_thread_resource(False)):
            batches = await collect_pages(on_resync_threads("thread"))

    assert batches == expected
    assert seen["statuses"] is None
    assert batches[0][0]["assignedTo"]["__typename"] == "MachineUser"


async def test_resync_threads_honors_thread_statuses_selector_when_exclude_done_is_false() -> (
    None
):
    seen: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
            pass

        async def get_threads(
            self, statuses: list[str] | None = None, include_links: bool = False
        ) -> Any:
            seen["statuses"] = statuses
            yield []

    with patch("main.PlainClient", FakeClient):
        assert on_resync_threads is not None
        async with resource_context(
            _thread_resource(False, thread_statuses=["TODO", "SNOOZED"])
        ):
            await collect_pages(on_resync_threads("thread"))

    assert seen["statuses"] == ["TODO", "SNOOZED"]


async def test_resync_threads_excludes_done_when_mapping_flag_is_set() -> None:
    seen: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
            pass

        async def get_threads(
            self, statuses: list[str] | None = None, include_links: bool = False
        ) -> Any:
            seen["statuses"] = statuses
            yield []

    with patch("main.PlainClient", FakeClient):
        assert on_resync_threads is not None
        async with resource_context(_thread_resource(True)):
            await collect_pages(on_resync_threads("thread"))

    assert seen["statuses"] == ["TODO", "SNOOZED"]


async def test_resync_threads_reads_exclude_flag_without_local_config_class() -> None:
    seen: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
            pass

        async def get_threads(
            self, statuses: list[str] | None = None, include_links: bool = False
        ) -> Any:
            seen["statuses"] = statuses
            yield []

    # Ocean parses the mapping with a second copy of integration.py, so the
    # live object is not this module's ThreadResourceConfig.
    config = cast(
        ResourceConfig,
        SimpleNamespace(
            kind="thread",
            selector=SimpleNamespace(exclude_done_threads=True),
        ),
    )
    assert not isinstance(config, ThreadResourceConfig)

    with patch("main.PlainClient", FakeClient):
        assert on_resync_threads is not None
        async with resource_context(config):
            await collect_pages(on_resync_threads("thread"))

    assert seen["statuses"] == ["TODO", "SNOOZED"]


def test_default_thread_queries_do_not_select_links() -> None:
    assert "links" not in node_selection(LIST_THREADS)
    assert "links" not in GET_THREAD


def test_links_thread_queries_select_capped_link_fields() -> None:
    for query in (LIST_THREADS_WITH_LINKS, GET_THREAD_WITH_LINKS):
        normalized = " ".join(query.split())
        assert (
            "links(first: 25) { pageInfo { hasNextPage } edges { node { id "
            "sourceType sourceId title url status linkType } } }"
        ) in normalized
        assert "threadFields {" in normalized


_LINKS: dict[str, Any] = {
    "pageInfo": {"hasNextPage": False},
    "edges": [
        {
            "node": {
                "id": "threadLink_1",
                "sourceType": "jira_issue",
                "sourceId": "105477",
                "title": "TEST",
                "url": "https://example.atlassian.net/browse/PORT-1",
                "status": "TODO",
                "linkType": "RELATED_TO",
            }
        }
    ],
}


async def test_get_threads_with_links_flattens_them() -> None:
    client = make_client()
    seen: dict[str, Any] = {}

    async def paginate_connection(
        query: str,
        operation_name: str,
        variables: dict[str, Any] | None,
        connection_path: str,
        *,
        after: str | None = None,
    ) -> Any:
        seen["query"] = query
        yield [
            {"id": "th_1", "links": _LINKS},
            {"id": "th_2", "links": {"pageInfo": {"hasNextPage": False}, "edges": []}},
        ]

    client.paginate_connection = paginate_connection  # type: ignore[method-assign]
    batches = await collect_pages(client.get_threads(include_links=True))

    assert seen["query"] is LIST_THREADS_WITH_LINKS
    assert batches[0][0]["links"] == [_LINKS["edges"][0]["node"]]
    assert batches[0][1]["links"] == []


async def test_get_threads_without_links_leaves_threads_untouched() -> None:
    client = make_client()
    seen: dict[str, Any] = {}

    async def paginate_connection(
        query: str,
        operation_name: str,
        variables: dict[str, Any] | None,
        connection_path: str,
        *,
        after: str | None = None,
    ) -> Any:
        seen["query"] = query
        yield [{"id": "th_1"}]

    client.paginate_connection = paginate_connection  # type: ignore[method-assign]
    client.get_workspace = AsyncMock(return_value=None)  # type: ignore[method-assign]
    batches = await collect_pages(client.get_threads())

    assert seen["query"] is LIST_THREADS
    assert batches == [[{"id": "th_1", "workspace": None}]]


async def test_get_thread_with_links_flattens_them() -> None:
    client = make_client()
    client.execute = AsyncMock(  # type: ignore[method-assign]
        return_value={"thread": {"id": "th_1", "links": _LINKS}}
    )
    client.get_workspace = AsyncMock(return_value=None)  # type: ignore[method-assign]

    result = await client.get_thread("th_1", include_links=True)

    assert result["links"] == [_LINKS["edges"][0]["node"]]
    client.execute.assert_awaited_once_with(
        GET_THREAD_WITH_LINKS, {"threadId": "th_1"}, "GetThread"
    )


def test_flatten_thread_links_warns_when_more_links_exist() -> None:
    from loguru import logger

    from plain.utils import flatten_thread_links

    messages: list[str] = []
    handler = logger.add(lambda message: messages.append(str(message)), level="WARNING")
    try:
        result = flatten_thread_links(
            {"id": "th_1", "links": {**_LINKS, "pageInfo": {"hasNextPage": True}}}
        )
    finally:
        logger.remove(handler)

    assert len(result["links"]) == 1
    assert any("th_1" in message and "more links" in message for message in messages)


async def test_resync_threads_passes_include_links_selector() -> None:
    seen: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
            pass

        async def get_threads(
            self, statuses: list[str] | None = None, include_links: bool = False
        ) -> Any:
            seen["include_links"] = include_links
            yield []

    assert on_resync_threads is not None
    for enabled in (False, True):
        config = _thread_resource(False)
        config.selector.include_links = enabled
        with patch("main.PlainClient", FakeClient):
            async with resource_context(config):
                await collect_pages(on_resync_threads("thread"))
        assert seen["include_links"] is enabled


def test_flatten_thread_links_validates_the_connection_shape() -> None:
    from loguru import logger

    from plain.utils import flatten_thread_links

    messages: list[str] = []
    handler = logger.add(lambda message: messages.append(str(message)), level="WARNING")
    try:
        malformed = flatten_thread_links(
            {"id": "th_1", "links": {"edges": [{"node": {"id": "threadLink_1"}}]}}
        )
        missing = flatten_thread_links({"id": "th_2"})
        extra_fields = flatten_thread_links(
            {
                "id": "th_3",
                "links": {
                    "edges": [
                        {
                            "node": {
                                "id": "threadLink_2",
                                "sourceType": "jira_issue",
                                "sourceId": "1",
                                "unexpected": True,
                            }
                        }
                    ]
                },
            }
        )
    finally:
        logger.remove(handler)

    assert malformed["links"] == []
    assert any(
        "th_1" in message and "unexpected links" in message for message in messages
    )
    assert missing["links"] == []
    assert extra_fields["links"] == [
        {
            "id": "threadLink_2",
            "sourceType": "jira_issue",
            "sourceId": "1",
            "title": None,
            "url": None,
            "status": None,
            "linkType": None,
        }
    ]


_WORKSPACE = {"id": "w_1", "name": "Port - Sandbox"}


def test_thread_queries_select_the_thread_url() -> None:
    assert "url" in node_selection(LIST_THREADS)
    assert "url" in node_selection(LIST_THREADS_WITH_LINKS)
    assert re.search(r"^\s+url$", GET_THREAD, re.MULTILINE)


async def test_get_threads_adds_the_workspace_to_every_thread() -> None:
    client = make_client()

    async def paginate_connection(*args: Any, **kwargs: Any) -> Any:
        yield [{"id": "th_1"}, {"id": "th_2"}]

    client.paginate_connection = paginate_connection  # type: ignore[method-assign]
    client.get_workspace = AsyncMock(return_value=_WORKSPACE)  # type: ignore[method-assign]

    batches = await collect_pages(client.get_threads())

    assert batches == [
        [
            {"id": "th_1", "workspace": _WORKSPACE},
            {"id": "th_2", "workspace": _WORKSPACE},
        ]
    ]
    client.get_workspace.assert_awaited_once()


async def test_get_thread_adds_the_workspace() -> None:
    client = make_client()
    client.execute = AsyncMock(return_value={"thread": {"id": "th_1"}})  # type: ignore[method-assign]
    client.get_workspace = AsyncMock(return_value=_WORKSPACE)  # type: ignore[method-assign]

    assert (await client.get_thread("th_1"))["workspace"] == _WORKSPACE


async def test_get_workspace_is_fetched_once_and_cached() -> None:
    client = make_client()
    client.execute = AsyncMock(  # type: ignore[method-assign]
        return_value={"myWorkspace": {"id": "w_1", "name": "Port - Sandbox", "x": 1}}
    )

    first = await client.get_workspace()
    second = await client.get_workspace()

    assert first == second == _WORKSPACE
    client.execute.assert_awaited_once()
    assert client.execute.await_args is not None
    assert client.execute.await_args.args[0] is MY_WORKSPACE


@pytest.mark.parametrize(
    "error",
    [
        PlainGraphQLError([{"message": "boom"}]),
        PlainHTTPError(500, "server error"),
        OceanAbortException("missing permission"),
    ],
)
async def test_get_workspace_failure_is_not_fatal_and_not_cached(
    error: Exception,
) -> None:
    client = make_client()
    client.execute = AsyncMock(side_effect=error)  # type: ignore[method-assign]

    assert await client.get_workspace() is None

    client.execute = AsyncMock(  # type: ignore[method-assign]
        return_value={"myWorkspace": _WORKSPACE}
    )
    assert await client.get_workspace() == _WORKSPACE


async def test_get_workspace_rejects_a_malformed_response() -> None:
    client = make_client()
    client.execute = AsyncMock(return_value={"myWorkspace": None})  # type: ignore[method-assign]

    assert await client.get_workspace() is None
