from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from clients.incremental import (
    CHANGE_FEED_OVERLAP,
    AUDIT_RECORDS_ENDPOINT,
    MAX_AUDIT_RECORDS_WINDOW,
    PagerDutyChangeFeedTooLargeError,
    PagerDutyChangeFeedUnavailableError,
    get_resource_ids_changed_between,
)
from clients.pagerduty import PAGE_SIZE, PagerDutyClient
from integration import PagerdutyScheduleAPIQueryParams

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


def audit_page(ids: list[str | None], next_cursor: str | None = None) -> dict[str, Any]:
    return {
        "records": [
            {
                "id": f"R-{i}",
                "root_resource": {"id": i, "type": "schedule_v3_reference"},
            }
            for i in ids
        ],
        "next_cursor": next_cursor,
        "limit": PAGE_SIZE,
    }


def router(
    pages: list[dict[str, Any]], schedules: dict[str, dict[str, Any]]
) -> AsyncMock:
    """A fake `send_api_request`: audit pages in order, schedules by id."""
    remaining = list(pages)

    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if endpoint == AUDIT_RECORDS_ENDPOINT:
            return remaining.pop(0)
        schedule_id = endpoint.split("/", 1)[1]
        if schedule_id not in schedules:
            return {}
        return {"schedule": schedules[schedule_id]}

    return AsyncMock(side_effect=fake)


async def collect(client: PagerDutyClient, *args: Any, **kwargs: Any) -> list[Any]:
    return [
        item
        async for batch in client.paginate_schedules(*args, **kwargs)
        for item in batch
    ]


@pytest.mark.asyncio
async def test_no_cursor_lists_schedules_with_the_selector_params(
    client: PagerDutyClient,
) -> None:
    params = PagerdutyScheduleAPIQueryParams(time_zone="UTC")

    async def pages(**kwargs: Any) -> Any:
        yield [{"id": "PS1"}]

    with patch.object(
        client, "paginate_request_to_pager_duty", side_effect=pages
    ) as paginate:
        result = await collect(client, params)

    assert result == [{"id": "PS1"}]
    paginate.assert_called_once_with(
        resource="schedules", params=params.generate_request_params()
    )


@pytest.mark.asyncio
async def test_cursor_reads_the_audit_trail_then_fetches_each_schedule_once(
    client: PagerDutyClient,
) -> None:
    send = router(
        [audit_page(["P1", "P2", "P1", None])],
        {"P1": {"id": "P1"}, "P2": {"id": "P2"}},
    )

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None, changed_since=CURSOR)

    assert [s["id"] for s in result] == ["P1", "P2"]
    endpoints = [call.kwargs["endpoint"] for call in send.call_args_list]
    assert endpoints == [AUDIT_RECORDS_ENDPOINT, "schedules/P1", "schedules/P2"]


@pytest.mark.asyncio
async def test_audit_request_asks_for_schedules_in_the_overlapped_window(
    client: PagerDutyClient,
) -> None:
    send = router([audit_page([])], {})

    with patch.object(client, "send_api_request", send):
        await collect(client, None, changed_since=CURSOR)

    params = send.call_args.kwargs["query_params"]
    assert params["root_resource_types[]"] == ["schedules", "schedules_v3"]
    assert params["actions[]"] == ["create", "update"]
    assert params["since"].startswith("2026-12-17T07:58:00")
    assert params["until"].startswith("2026-12-17T09:00:00")
    assert params["limit"] == PAGE_SIZE
    assert "cursor" not in params
    assert CHANGE_FEED_OVERLAP == timedelta(minutes=2)


@pytest.mark.asyncio
async def test_each_schedule_is_fetched_with_the_selector_params(
    client: PagerDutyClient,
) -> None:
    params = PagerdutyScheduleAPIQueryParams(
        include=["schedule_layers"], time_zone="UTC"
    )
    send = router([audit_page(["P1"])], {"P1": {"id": "P1"}})

    with patch.object(client, "send_api_request", send):
        await collect(client, params, changed_since=CURSOR)

    fetch = send.call_args_list[1].kwargs
    assert fetch["endpoint"] == "schedules/P1"
    assert fetch["query_params"] == params.generate_request_params()


@pytest.mark.asyncio
async def test_audit_records_are_paged_with_the_cursor(
    client: PagerDutyClient,
) -> None:
    send = router(
        [audit_page(["P1"], next_cursor="c2"), audit_page(["P2"])],
        {"P1": {"id": "P1"}, "P2": {"id": "P2"}},
    )

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None, changed_since=CURSOR)

    assert [s["id"] for s in result] == ["P1", "P2"]
    audit_calls = [
        c for c in send.call_args_list if c.kwargs["endpoint"] == AUDIT_RECORDS_ENDPOINT
    ]
    assert "cursor" not in audit_calls[0].kwargs["query_params"]
    assert audit_calls[1].kwargs["query_params"]["cursor"] == "c2"


@pytest.mark.asyncio
async def test_a_deleted_schedule_is_skipped(client: PagerDutyClient) -> None:
    send = router([audit_page(["P1", "P2"])], {"P1": {"id": "P1"}})

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None, changed_since=CURSOR)

    assert [s["id"] for s in result] == ["P1"]


@pytest.mark.asyncio
async def test_an_error_while_fetching_a_schedule_is_raised(
    client: PagerDutyClient,
) -> None:
    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if endpoint == AUDIT_RECORDS_ENDPOINT:
            return audit_page(["P1"])
        raise httpx.HTTPStatusError(
            "boom", request=MagicMock(), response=MagicMock(status_code=500)
        )

    with patch.object(client, "send_api_request", AsyncMock(side_effect=fake)):
        with pytest.raises(httpx.HTTPStatusError):
            await collect(client, None, changed_since=CURSOR)


@pytest.mark.asyncio
async def test_a_too_large_audit_window_falls_back_to_listing_schedules(
    client: PagerDutyClient,
) -> None:
    listed = [{"id": "PS1"}, {"id": "PS2"}]

    async def fake_list(*args: Any, **kwargs: Any) -> Any:
        yield listed

    with (
        patch(
            "clients.pagerduty.get_resource_ids_changed_between",
            AsyncMock(side_effect=PagerDutyChangeFeedTooLargeError("too large")),
        ),
        patch.object(client, "paginate_request_to_pager_duty", fake_list),
    ):
        result = await collect(client, None, changed_since=CURSOR)

    assert result == listed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "feed_error",
    [
        PagerDutyChangeFeedUnavailableError("unexpected response"),
        httpx.HTTPStatusError(
            "forbidden", request=MagicMock(), response=MagicMock(status_code=403)
        ),
    ],
)
async def test_an_unreadable_audit_trail_fails_the_run(
    client: PagerDutyClient, feed_error: Exception
) -> None:
    # The run must fail so the cursor does not advance past changes it never saw.
    list_schedules = MagicMock()

    with (
        patch(
            "clients.pagerduty.get_resource_ids_changed_between",
            AsyncMock(side_effect=feed_error),
        ),
        patch.object(client, "paginate_request_to_pager_duty", list_schedules),
    ):
        with pytest.raises(type(feed_error)):
            await collect(client, None, changed_since=CURSOR)

    list_schedules.assert_not_called()


@pytest.mark.asyncio
async def test_a_window_longer_than_the_audit_trail_allows_raises(
    client: PagerDutyClient,
) -> None:
    with pytest.raises(PagerDutyChangeFeedTooLargeError):
        await get_resource_ids_changed_between(
            client,
            ["schedules"],
            NOW - MAX_AUDIT_RECORDS_WINDOW - timedelta(seconds=1),
            NOW,
            PAGE_SIZE,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("pages", [[{}], [audit_page(["P1"], next_cursor="c2"), {}]])
async def test_an_empty_audit_response_is_not_read_as_no_changes(
    client: PagerDutyClient, pages: list[dict[str, Any]]
) -> None:
    # `send_api_request` turns a 404 into `{}`, on any page.
    send = router(pages, {"P1": {"id": "P1"}})

    with patch.object(client, "send_api_request", send):
        with pytest.raises(PagerDutyChangeFeedUnavailableError):
            await get_resource_ids_changed_between(
                client, ["schedules"], CURSOR, NOW, PAGE_SIZE
            )
