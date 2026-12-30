from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError
from port_ocean.utils.relative_time import days_ago, to_rfc3339

from clients.pagerduty import MAX_PAGERDUTY_RESOURCES, PAGE_SIZE, PagerDutyClient
from clients.incremental import (
    CHANGE_FEED_OVERLAP,
    PagerDutyChangeFeedTooLargeError,
    PagerDutyChangeFeedUnavailableError,
    build_single_incident_params,
    get_incident_ids_changed_between,
    incident_matches_query_params,
)
from integration import PagerdutyIncidentAPIQueryParams

CURSOR = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    try:
        mock_ocean_app = MagicMock()
        mock_ocean_app.config.integration.config = {
            "token": "mock-token",
            "api_url": "https://api.pagerduty.com",
        }
        mock_ocean_app.config.client_timeout = 30.0
        mock_ocean_app.integration_router = MagicMock()
        mock_ocean_app.port_client = MagicMock()
        mock_ocean_app.base_url = "https://app.example.com"
        mock_ocean_app.cache_provider = AsyncMock()
        mock_ocean_app.cache_provider.get.return_value = None
        mock_ocean_app.centralized_rate_limiter = None
        initialize_port_ocean_context(mock_ocean_app)
    except PortOceanContextAlreadyInitializedError:
        pass


@pytest.fixture
def client() -> PagerDutyClient:
    return PagerDutyClient("mock-token", "https://api.pagerduty.com", None)


@pytest.fixture(autouse=True)
def frozen_now() -> Any:
    with patch("clients.pagerduty.datetime") as mocked:
        mocked.now.return_value = NOW
        yield mocked


def entry(incident_id: str | None) -> dict[str, Any]:
    return {"id": f"LE-{incident_id}", "incident": {"id": incident_id}}


def incident(incident_id: str, **overrides: Any) -> dict[str, Any]:
    return {
        "id": incident_id,
        "status": "resolved",
        "urgency": "high",
        "created_at": to_rfc3339(days_ago(1)),
        "service": {"id": "PS1"},
        **overrides,
    }


def feed_page(
    ids: list[str | None], more: bool = False, limit: int = PAGE_SIZE
) -> dict[str, Any]:
    return {
        "log_entries": [entry(i) for i in ids],
        "more": more,
        "limit": limit,
        "offset": 0,
    }


def router(
    pages: list[dict[str, Any]], incidents: dict[str, dict[str, Any]]
) -> AsyncMock:
    """A fake `send_api_request`: log entry pages in order, incidents by id."""
    remaining = list(pages)

    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if endpoint == "log_entries":
            return remaining.pop(0)
        incident_id = endpoint.split("/", 1)[1]
        if incident_id not in incidents:
            return {}
        return {"incident": incidents[incident_id]}

    return AsyncMock(side_effect=fake)


async def collect(client: PagerDutyClient, *args: Any, **kwargs: Any) -> list[Any]:
    return [
        incident
        async for batch in client.paginate_incidents(*args, **kwargs)
        for incident in batch
    ]


@pytest.mark.asyncio
async def test_cursor_reads_log_entries_then_fetches_each_changed_incident_once(
    client: PagerDutyClient,
) -> None:
    send = router(
        [feed_page(["P1", "P2", "P1", None])],
        {"P1": incident("P1"), "P2": incident("P2")},
    )
    params = PagerdutyIncidentAPIQueryParams(include=["assignees"])

    with patch.object(client, "send_api_request", send):
        result = await collect(client, params, changed_since=CURSOR)

    assert [i["id"] for i in result] == ["P1", "P2"]
    log_call = send.call_args_list[0]
    assert log_call.kwargs["endpoint"] == "log_entries"
    assert log_call.kwargs["query_params"] == {
        "since": "2026-12-17T07:58:00Z",
        "until": "2026-12-17T09:00:00Z",
        "is_overview": "true",
        "limit": PAGE_SIZE,
        "offset": 0,
    }
    gets = [c for c in send.call_args_list if c.kwargs["endpoint"] != "log_entries"]
    assert sorted(c.kwargs["endpoint"] for c in gets) == [
        "incidents/P1",
        "incidents/P2",
    ]
    assert all(c.kwargs["query_params"] == {"include[]": ["assignees"]} for c in gets)


@pytest.mark.asyncio
async def test_window_starts_before_the_cursor_by_the_overlap(
    client: PagerDutyClient,
) -> None:
    send = router([feed_page([])], {})

    with patch.object(client, "send_api_request", send):
        assert await collect(client, None, changed_since=CURSOR) == []

    since = send.call_args_list[0].kwargs["query_params"]["since"]
    assert since == (CURSOR - CHANGE_FEED_OVERLAP).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert len(send.call_args_list) == 1


@pytest.mark.asyncio
async def test_log_entries_are_paged_with_offset(client: PagerDutyClient) -> None:
    send = router(
        [feed_page(["P1"], more=True), feed_page(["P2"])],
        {"P1": incident("P1"), "P2": incident("P2")},
    )

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None, changed_since=CURSOR)

    assert [i["id"] for i in result] == ["P1", "P2"]
    offsets = [
        c.kwargs["query_params"]["offset"]
        for c in send.call_args_list
        if c.kwargs["endpoint"] == "log_entries"
    ]
    assert offsets == [0, PAGE_SIZE]


@pytest.mark.asyncio
async def test_deleted_incident_is_skipped(client: PagerDutyClient) -> None:
    send = router([feed_page(["P1", "GONE"])], {"P1": incident("P1")})

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None, changed_since=CURSOR)

    assert [i["id"] for i in result] == ["P1"]


@pytest.mark.asyncio
async def test_selector_filters_are_applied_to_fetched_incidents(
    client: PagerDutyClient,
) -> None:
    send = router(
        [feed_page(["OPEN", "RESOLVED"])],
        {
            "OPEN": incident("OPEN", status="triggered"),
            "RESOLVED": incident("RESOLVED"),
        },
    )
    params = PagerdutyIncidentAPIQueryParams(statuses=["resolved"])

    with patch.object(client, "send_api_request", send):
        result = await collect(client, params, changed_since=CURSOR)

    assert [i["id"] for i in result] == ["RESOLVED"]


@pytest.mark.asyncio
async def test_an_error_while_fetching_an_incident_is_raised(
    client: PagerDutyClient,
) -> None:
    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if endpoint == "log_entries":
            return feed_page(["P1"])
        raise httpx.HTTPStatusError(
            "boom", request=MagicMock(), response=MagicMock(status_code=500)
        )

    with patch.object(client, "send_api_request", AsyncMock(side_effect=fake)):
        with pytest.raises(httpx.HTTPStatusError):
            await collect(client, None, changed_since=CURSOR)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "feed_error",
    [
        PagerDutyChangeFeedTooLargeError("too large"),
        PagerDutyChangeFeedUnavailableError("unexpected response"),
        httpx.HTTPStatusError(
            "boom", request=MagicMock(), response=MagicMock(status_code=500)
        ),
    ],
)
async def test_an_unreadable_change_feed_fails_the_run(
    client: PagerDutyClient, feed_error: Exception
) -> None:
    # The run must fail so the cursor does not advance past changes it never saw.
    list_incidents = MagicMock()

    with (
        patch(
            "clients.pagerduty.get_incident_ids_changed_between",
            AsyncMock(side_effect=feed_error),
        ),
        patch.object(client, "paginate_request_to_pager_duty", list_incidents),
    ):
        with pytest.raises(type(feed_error)):
            await collect(client, None, changed_since=CURSOR)

    list_incidents.assert_not_called()


@pytest.mark.asyncio
async def test_a_window_beyond_the_pagination_cap_raises(
    client: PagerDutyClient,
) -> None:
    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return feed_page(["P1"], more=True)

    with patch.object(client, "send_api_request", AsyncMock(side_effect=fake)):
        with pytest.raises(PagerDutyChangeFeedTooLargeError):
            await get_incident_ids_changed_between(
                client, CURSOR, NOW, PAGE_SIZE, MAX_PAGERDUTY_RESOURCES
            )


def matches(params: PagerdutyIncidentAPIQueryParams, incident: dict[str, Any]) -> bool:
    return incident_matches_query_params(incident, params)


class TestIncidentMatches:
    def test_empty_selector_matches_a_recent_incident(self) -> None:
        assert matches(PagerdutyIncidentAPIQueryParams(), incident("P1"))

    def test_without_dates_an_incident_older_than_a_month_is_left_out(self) -> None:
        old = incident("P1", created_at="2020-01-01T00:00:00Z")
        assert not matches(PagerdutyIncidentAPIQueryParams(), old)

    def test_an_explicit_since_keeps_an_older_incident(self) -> None:
        old = incident("P1", created_at="2020-01-01T00:00:00Z")
        assert matches(
            PagerdutyIncidentAPIQueryParams(since="2019-01-01T00:00:00Z"), old
        )

    def test_date_range_all_ignores_the_window(self) -> None:
        old = incident("P1", created_at="2020-01-01T00:00:00Z")
        assert matches(PagerdutyIncidentAPIQueryParams(date_range="all"), old)

    def test_since_and_until_bound_the_creation_time(self) -> None:
        params = PagerdutyIncidentAPIQueryParams(
            since="2026-12-01T00:00:00Z", until="2026-12-05T00:00:00Z"
        )
        assert not matches(params, incident("P1", created_at="2026-12-10T00:00:00Z"))
        assert matches(params, incident("P1", created_at="2026-12-03T00:00:00Z"))

    @pytest.mark.parametrize(
        "params, passing, failing",
        [
            ({"statuses": ["resolved"]}, {}, {"status": "triggered"}),
            ({"urgencies": ["high"]}, {}, {"urgency": "low"}),
            ({"service_ids": ["PS1"]}, {}, {"service": {"id": "PS2"}}),
            ({"incident_key": "k1"}, {"incident_key": "k1"}, {"incident_key": "k2"}),
            (
                {"team_ids": ["T1"]},
                {"teams": [{"id": "T1"}]},
                {"teams": [{"id": "T2"}]},
            ),
            (
                {"user_ids": ["U1"]},
                {"assignments": [{"assignee": {"id": "U1"}}]},
                {"assignments": []},
            ),
        ],
    )
    def test_list_filters(
        self,
        params: dict[str, Any],
        passing: dict[str, Any],
        failing: dict[str, Any],
    ) -> None:
        selector = PagerdutyIncidentAPIQueryParams(**params)
        assert matches(selector, incident("P1", **passing))
        assert not matches(selector, incident("P1", **failing))

    def test_single_incident_params_keep_only_include(self) -> None:
        params = PagerdutyIncidentAPIQueryParams(
            include=["assignees", "teams"], statuses=["resolved"], since="2026-12-01"
        )
        assert build_single_incident_params(params) == {
            "include[]": ["assignees", "teams"]
        }
        assert build_single_incident_params(PagerdutyIncidentAPIQueryParams()) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("pages", [[{}], [feed_page(["P1"], more=True), {}]])
async def test_an_empty_log_entries_response_is_not_read_as_no_changes(
    client: PagerDutyClient, pages: list[dict[str, Any]]
) -> None:
    # `send_api_request` turns a 404 into `{}`, on any page.
    send = router(pages, {"P1": incident("P1")})

    with patch.object(client, "send_api_request", send):
        with pytest.raises(PagerDutyChangeFeedUnavailableError):
            await get_incident_ids_changed_between(
                client, CURSOR, NOW, PAGE_SIZE, MAX_PAGERDUTY_RESOURCES
            )
