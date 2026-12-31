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
from pydantic.v1 import ValidationError

from clients.shift_schedules import normalize_shift_schedule
from clients.pagerduty import PagerDutyClient, PagerDutyEndpointNotFoundError
from integration import PagerdutyShiftScheduleAPIQueryParams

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
    shift: dict[str, dict[str, Any]],
    audit: list[str] | None = None,
) -> AsyncMock:
    """A fake `send_api_request`: the shift list and details, and the audit trail."""

    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if endpoint == AUDIT_RECORDS_ENDPOINT:
            return {"records": [{"root_resource": {"id": i}} for i in audit or []]}
        if endpoint == "v3/schedules":
            return {
                "schedules": [{"id": i} for i in shift],
                "more": False,
                "limit": 100,
            }
        schedule_id = endpoint.rsplit("/", 1)[1]
        return {"schedule": shift[schedule_id]} if schedule_id in shift else {}

    return AsyncMock(side_effect=fake)


async def collect(client: PagerDutyClient, *args: Any, **kwargs: Any) -> list[Any]:
    return [
        item
        async for batch in client.paginate_shift_schedules(*args, **kwargs)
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


def test_null_collections_and_members_without_an_id_are_tolerated() -> None:
    body = detail("P1", {"type": "user_member"}, {"type": "empty_member"})
    body["rotations"].append({"events": None})
    body["rotations"].append({})
    body["rotations"].append(
        {"events": [{"assignment_strategy": None}, {"assignment_strategy": {}}]}
    )

    assert normalize_shift_schedule(body)["users"] == []
    assert normalize_shift_schedule({**body, "rotations": None})["users"] == []


def test_the_other_fields_of_the_response_are_kept() -> None:
    body = detail("P1", user("U1"))
    body["teams"] = [{"id": "T1"}]

    result = normalize_shift_schedule({"schedule": body})

    assert result["teams"] == [{"id": "T1"}]
    assert result["rotations"] == body["rotations"]


@pytest.mark.parametrize(
    "broken",
    [
        {"rotations": {"events": []}},
        {"rotations": [{"events": [{"assignment_strategy": {"members": ["U1"]}}]}]},
        {"rotations": [{"events": [{"effective_until": "not a date"}]}]},
    ],
)
def test_a_response_of_an_unexpected_shape_fails_to_parse(
    broken: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        normalize_shift_schedule({"id": "P1", **broken})


def test_the_users_of_the_response_are_kept_and_merged_with_the_members() -> None:
    body = detail("P1", user("U1"), user("U2"))
    body["users"] = [
        {"id": "U2", "type": "user_reference", "summary": "Ada"},
        {"id": "U3", "type": "user_reference"},
        {"type": "user_reference"},
    ]

    assert normalize_shift_schedule(body)["users"] == [
        {"id": "U2", "type": "user_reference", "summary": "Ada"},
        {"id": "U3", "type": "user_reference"},
        {"id": "U1", "type": "user_reference"},
    ]


def test_a_schedule_without_rotations_keeps_the_users_of_the_response() -> None:
    body = {
        "id": "P1",
        "rotations": [],
        "users": [{"id": "U9", "type": "user_reference"}],
    }

    assert normalize_shift_schedule(body)["users"] == [
        {"id": "U9", "type": "user_reference"}
    ]


def test_a_schedule_with_only_empty_members_has_no_users() -> None:
    body = detail("P1", {"type": "empty_member"})
    body["users"] = []

    assert normalize_shift_schedule(body)["users"] == []


@pytest.mark.asyncio
async def test_the_users_are_always_requested_on_the_detail_call(
    client: PagerDutyClient,
) -> None:
    send = router({"S1": detail("S1")})

    with patch.object(client, "send_api_request", send):
        await collect(client, None)

    assert send.call_args_list[-1].kwargs["query_params"]["include[]"] == ["users"]


@pytest.mark.asyncio
async def test_full_resync_lists_then_fetches_each_schedule(
    client: PagerDutyClient,
) -> None:
    send = router({"S1": detail("S1", user("U1"))})

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None)

    assert [s["id"] for s in result] == ["S1"]
    assert result[0]["users"] == [{"id": "U1", "type": "user_reference"}]
    endpoints = [c.kwargs["endpoint"] for c in send.call_args_list]
    assert endpoints == ["v3/schedules", "v3/schedules/S1"]


@pytest.mark.asyncio
async def test_incremental_reads_the_shift_schedule_audit_trail(
    client: PagerDutyClient,
) -> None:
    send = router({"S1": detail("S1", user("U1"))}, audit=["S1"])

    with patch.object(client, "send_api_request", send):
        result = await collect(client, None, changed_since=CURSOR)

    assert [s["id"] for s in result] == ["S1"]
    endpoints = [c.kwargs["endpoint"] for c in send.call_args_list]
    assert endpoints == [AUDIT_RECORDS_ENDPOINT, "v3/schedules/S1"]
    audit_params = send.call_args_list[0].kwargs["query_params"]
    assert audit_params["root_resource_types[]"] == ["schedules_v3"]
    assert audit_params["since"].startswith("2026-12-17T07:58:00")


@pytest.mark.asyncio
async def test_a_deleted_shift_schedule_is_skipped(client: PagerDutyClient) -> None:
    send = router({}, audit=["S1"])

    with patch.object(client, "send_api_request", send):
        assert await collect(client, None, changed_since=CURSOR) == []


def test_since_and_until_are_accepted_together_or_not_at_all() -> None:
    assert PagerdutyShiftScheduleAPIQueryParams().generate_request_params() == {}
    both = PagerdutyShiftScheduleAPIQueryParams(since=1, until=1)
    assert {"since", "until"} <= set(both.generate_request_params())


def test_until_may_reach_the_longest_window_pagerduty_accepts() -> None:
    params = PagerdutyShiftScheduleAPIQueryParams(since=1, until=36)

    assert "until" in params.generate_request_params()


def test_an_until_beyond_what_pagerduty_accepts_is_rejected() -> None:
    with pytest.raises(ValidationError, match="less than or equal to 36"):
        PagerdutyShiftScheduleAPIQueryParams(since=1, until=37)


@pytest.mark.parametrize("since, until", [(1, None), (None, 1)])
def test_a_window_with_one_bound_is_rejected(
    since: int | None, until: int | None
) -> None:
    with pytest.raises(ValidationError, match="since and until must be set together"):
        PagerdutyShiftScheduleAPIQueryParams(since=since, until=until)


@pytest.mark.asyncio
async def test_the_selector_params_reach_the_detail_call(
    client: PagerDutyClient,
) -> None:
    params = PagerdutyShiftScheduleAPIQueryParams(
        include=["final_schedule"], time_zone="UTC", since=1, until=1
    )
    send = router({"S1": detail("S1")})

    with patch.object(client, "send_api_request", send):
        await collect(client, params)

    sent = send.call_args_list[-1].kwargs["query_params"]
    assert sent["time_zone"] == "UTC"
    assert sent["include[]"] == ["final_schedule", "users"]
    assert "since" in sent


@pytest.mark.asyncio
async def test_an_unreadable_audit_trail_raises(client: PagerDutyClient) -> None:
    with patch.object(client, "send_api_request", AsyncMock(return_value={})):
        with pytest.raises(PagerDutyChangeFeedUnavailableError):
            await collect(client, None, changed_since=CURSOR)


@pytest.mark.asyncio
async def test_an_error_fetching_a_shift_schedule_is_raised(
    client: PagerDutyClient,
) -> None:
    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if endpoint == "v3/schedules":
            return {"schedules": [{"id": "S1"}], "more": False, "limit": 100}
        raise httpx.ConnectError("boom")

    with patch.object(client, "send_api_request", AsyncMock(side_effect=fake)):
        with pytest.raises(httpx.HTTPError):
            await collect(client, None)


@pytest.mark.asyncio
async def test_a_404_on_the_list_fails_instead_of_ending_it(
    client: PagerDutyClient,
) -> None:
    send = AsyncMock(return_value={})

    with patch.object(client, "send_api_request", send):
        with pytest.raises(PagerDutyEndpointNotFoundError):
            await collect(client, None)

    assert [c.kwargs["endpoint"] for c in send.call_args_list] == ["v3/schedules"]


@pytest.mark.asyncio
async def test_a_404_on_a_later_page_does_not_leave_a_partial_list(
    client: PagerDutyClient,
) -> None:
    pages = [{"schedules": [{"id": "S1"}], "more": True, "limit": 100}, {}]
    send = AsyncMock(side_effect=pages)

    with patch.object(client, "send_api_request", send):
        with pytest.raises(PagerDutyEndpointNotFoundError):
            await collect(client, None)

    assert send.await_count == 2
