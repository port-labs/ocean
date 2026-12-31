from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from clients.incremental import (
    AUDIT_RECORDS_ENDPOINT,
    PagerDutyChangeFeedUnavailableError,
)
from clients.shift_schedules import normalize_shift_schedule
from clients.pagerduty import PagerDutyClient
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


def detail(
    schedule_id: str, *members: dict[str, Any], ended: str | None = None
) -> dict[str, Any]:
    return {
        "id": schedule_id,
        "name": f"name-{schedule_id}",
        "time_zone": "UTC",
        "rotations": [
            {
                "events": [
                    {
                        "effective_until": ended,
                        "assignment_strategy": {"members": list(members)},
                    }
                ]
            }
        ],
    }


def user(user_id: str) -> dict[str, Any]:
    return {"type": "user_member", "user_id": user_id}


def router(
    classic_ids: list[str],
    shift: dict[str, dict[str, Any]],
    audit: dict[str, list[str]] | None = None,
) -> AsyncMock:
    """A fake `send_api_request`: classic list, shift list and details, audit by type."""

    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        params = kwargs.get("query_params") or {}
        if endpoint == AUDIT_RECORDS_ENDPOINT:
            ids = (audit or {})[params["root_resource_types[]"][0]]
            return {"records": [{"root_resource": {"id": i}} for i in ids]}
        if endpoint == "schedules":
            return {
                "schedules": [{"id": i} for i in classic_ids],
                "more": False,
                "limit": 100,
            }
        if endpoint == "v3/schedules":
            return {
                "schedules": [{"id": i} for i in shift],
                "more": False,
                "limit": 100,
            }
        prefix, schedule_id = endpoint.rsplit("/", 1)
        if prefix == "schedules":
            return {"schedule": {"id": schedule_id}}
        return {"schedule": shift[schedule_id]} if schedule_id in shift else {}

    return AsyncMock(side_effect=fake)


async def collect(client: PagerDutyClient, *args: Any, **kwargs: Any) -> list[Any]:
    return [
        item
        async for batch in client.paginate_schedules(*args, **kwargs)
        for item in batch
    ]


def test_members_become_distinct_users() -> None:
    result = normalize_shift_schedule(
        detail("P1", user("U1"), {"type": "empty_member"}, user("U2"), user("U1"))
    )

    assert result["users"] == [
        {"id": "U1", "type": "user_reference"},
        {"id": "U2", "type": "user_reference"},
    ]
    assert result["name"] == "name-P1"


def test_events_that_ended_do_not_count() -> None:
    old = detail("P1", user("U1"), ended="2020-01-01T00:00:00Z")
    future = detail("P1", user("U2"), ended="2999-01-01T00:00:00Z")
    old["rotations"][0]["events"].extend(future["rotations"][0]["events"])

    assert normalize_shift_schedule(old)["users"] == [
        {"id": "U2", "type": "user_reference"}
    ]


def test_an_unwrapped_or_empty_response() -> None:
    assert normalize_shift_schedule(detail("P1"))["id"] == "P1"
    assert normalize_shift_schedule({}) == {}


@pytest.mark.asyncio
async def test_full_resync_lists_classic_then_shift_schedules(
    client: PagerDutyClient,
) -> None:
    send = router(["C1"], {"S1": detail("S1", user("U1"))})

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None)

    assert [s["id"] for s in result] == ["C1", "S1"]
    assert result[1]["users"] == [{"id": "U1", "type": "user_reference"}]
    endpoints = [c.kwargs["endpoint"] for c in send.call_args_list]
    assert endpoints == ["schedules", "v3/schedules", "v3/schedules/S1"]


@pytest.mark.asyncio
async def test_incremental_asks_the_audit_trail_for_each_flavor(
    client: PagerDutyClient,
) -> None:
    send = router(
        [],
        {"S1": detail("S1", user("U1"))},
        audit={"schedules": ["C1"], "schedules_v3": ["S1"]},
    )

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None, changed_since=CURSOR)

    assert [s["id"] for s in result] == ["C1", "S1"]
    endpoints = [c.kwargs["endpoint"] for c in send.call_args_list]
    assert endpoints == [
        AUDIT_RECORDS_ENDPOINT,
        "schedules/C1",
        AUDIT_RECORDS_ENDPOINT,
        "v3/schedules/S1",
    ]
    types = [
        c.kwargs["query_params"]["root_resource_types[]"]
        for c in send.call_args_list
        if c.kwargs["endpoint"] == AUDIT_RECORDS_ENDPOINT
    ]
    assert types == [["schedules"], ["schedules_v3"]]


@pytest.mark.asyncio
async def test_a_deleted_shift_schedule_is_skipped(client: PagerDutyClient) -> None:
    send = router([], {}, audit={"schedules": [], "schedules_v3": ["S1"]})

    with patch.object(client, "send_api_request", send):
        assert await collect(client, None, changed_since=CURSOR) == []


@pytest.mark.asyncio
async def test_only_the_accepted_selector_params_reach_the_detail_call(
    client: PagerDutyClient,
) -> None:
    params = PagerdutyScheduleAPIQueryParams(
        include=["schedule_layers", "final_schedule"], time_zone="UTC", since=1
    )
    send = router([], {"S1": detail("S1")})

    with patch.object(client, "send_api_request", send):
        await collect(client, params)

    sent = send.call_args_list[-1].kwargs["query_params"]
    assert sent["time_zone"] == "UTC"
    assert sent["include[]"] == ["final_schedule"]
    assert "since" in sent


@pytest.mark.asyncio
async def test_an_unreadable_audit_trail_raises_for_shift_schedules(
    client: PagerDutyClient,
) -> None:
    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if kwargs["query_params"]["root_resource_types[]"] == ["schedules"]:
            return {"records": []}
        return {}

    with patch.object(client, "send_api_request", AsyncMock(side_effect=fake)):
        with pytest.raises(PagerDutyChangeFeedUnavailableError):
            await collect(client, None, changed_since=CURSOR)


@pytest.mark.asyncio
async def test_an_error_fetching_a_shift_schedule_is_raised(
    client: PagerDutyClient,
) -> None:
    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if endpoint == "v3/schedules":
            return {"schedules": [{"id": "S1"}], "more": False, "limit": 100}
        if endpoint == "schedules":
            return {"schedules": [], "more": False, "limit": 100}
        raise httpx.ConnectError("boom")

    with patch.object(client, "send_api_request", AsyncMock(side_effect=fake)):
        with pytest.raises(httpx.HTTPError):
            await collect(client, None)
