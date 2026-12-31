from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from clients.incremental import (
    AUDIT_RECORDS_ENDPOINT,
    resource_matches_list_filters,
)
from clients.pagerduty import PagerDutyClient
from kinds import Kinds
from integration import (
    PagerdutyEscalationPolicyAPIQueryParams,
    PagerdutyServiceAPIQueryParams,
)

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


def router(ids: list[str], key: str, resources: dict[str, dict[str, Any]]) -> AsyncMock:
    async def fake(endpoint: str, **kwargs: Any) -> dict[str, Any]:
        if endpoint == AUDIT_RECORDS_ENDPOINT:
            return {
                "records": [{"root_resource": {"id": i}} for i in ids],
                "next_cursor": None,
            }
        resource_id = endpoint.split("/", 1)[1]
        return {key: resources[resource_id]} if resource_id in resources else {}

    return AsyncMock(side_effect=fake)


async def collect(generator: Any) -> list[dict[str, Any]]:
    return [item async for batch in generator for item in batch]


@pytest.mark.asyncio
async def test_services_without_a_cursor_list_with_the_selector_params(
    client: PagerDutyClient,
) -> None:
    params = PagerdutyServiceAPIQueryParams(team_ids=["PT1"])

    async def pages(**kwargs: Any) -> Any:
        yield [{"id": "PS1"}]

    with patch.object(
        client, "paginate_request_to_pager_duty", side_effect=pages
    ) as paginate:
        result = await collect(client.paginate_audited_resource(Kinds.SERVICES, params))

    assert result == [{"id": "PS1"}]
    paginate.assert_called_once_with(
        resource="services", params=params.generate_request_params()
    )


@pytest.mark.asyncio
async def test_services_with_a_cursor_read_the_audit_trail_then_fetch_by_id(
    client: PagerDutyClient,
) -> None:
    send = router(["PS1", "PS2"], "service", {"PS1": {"id": "PS1"}})

    with patch.object(client, "send_api_request", send):
        result = await collect(
            client.paginate_audited_resource(Kinds.SERVICES, None, changed_since=CURSOR)
        )

    # PS2 was deleted (404 -> empty body) and is skipped.
    assert [s["id"] for s in result] == ["PS1"]
    audit = send.call_args_list[0].kwargs["query_params"]
    assert audit["root_resource_types[]"] == ["services"]


@pytest.mark.asyncio
async def test_list_only_filters_are_not_sent_but_applied_to_the_fetched_service(
    client: PagerDutyClient,
) -> None:
    params = PagerdutyServiceAPIQueryParams(
        include=["teams"], team_ids=["PT1"], sort_by="name"
    )
    send = router(
        ["PS1", "PS2"],
        "service",
        {
            "PS1": {"id": "PS1", "teams": [{"id": "PT1"}]},
            "PS2": {"id": "PS2", "teams": [{"id": "PT9"}]},
        },
    )

    with patch.object(client, "send_api_request", send):
        result = await collect(
            client.paginate_audited_resource(
                Kinds.SERVICES, params, changed_since=CURSOR
            )
        )

    assert [s["id"] for s in result] == ["PS1"]
    fetch = send.call_args_list[1].kwargs["query_params"]
    assert fetch == {"include[]": ["teams"]}


@pytest.mark.asyncio
async def test_escalation_policies_with_a_cursor_fetch_changed_policies(
    client: PagerDutyClient,
) -> None:
    send = router(["PE1"], "escalation_policy", {"PE1": {"id": "PE1"}})

    with patch.object(client, "send_api_request", send):
        result = await collect(
            client.paginate_audited_resource(
                Kinds.ESCALATION_POLICIES,
                PagerdutyEscalationPolicyAPIQueryParams(),
                changed_since=CURSOR,
            )
        )

    assert result == [{"id": "PE1"}]
    assert send.call_args_list[0].kwargs["query_params"]["root_resource_types[]"] == [
        "escalation_policies"
    ]
    assert send.call_args_list[1].kwargs["endpoint"] == "escalation_policies/PE1"


@pytest.mark.asyncio
async def test_unreadable_audit_trail_fails_the_policies_run(
    client: PagerDutyClient,
) -> None:
    failing = AsyncMock(
        side_effect=httpx.HTTPStatusError(
            "forbidden", request=MagicMock(), response=MagicMock()
        )
    )
    list_policies = MagicMock()
    with (
        patch.object(client, "send_api_request", failing),
        patch.object(client, "paginate_request_to_pager_duty", list_policies),
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await collect(
                client.paginate_audited_resource(
                    Kinds.ESCALATION_POLICIES, None, changed_since=CURSOR
                )
            )

    list_policies.assert_not_called()


def test_user_ids_filter_matches_policy_targets() -> None:
    policy = {"escalation_rules": [{"targets": [{"id": "PU1"}]}]}
    assert resource_matches_list_filters(policy, {"user_ids[]": ["PU1"]})
    assert not resource_matches_list_filters(policy, {"user_ids[]": ["PU2"]})
    assert resource_matches_list_filters(policy, None)


@pytest.mark.asyncio
async def test_unreadable_audit_trail_fails_the_services_run(
    client: PagerDutyClient,
) -> None:
    failing = AsyncMock(
        side_effect=httpx.HTTPStatusError(
            "forbidden", request=MagicMock(), response=MagicMock()
        )
    )
    list_services = MagicMock()
    with (
        patch.object(client, "send_api_request", failing),
        patch.object(client, "paginate_request_to_pager_duty", list_services),
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await collect(
                client.paginate_audited_resource(
                    Kinds.SERVICES, None, changed_since=CURSOR
                )
            )

    list_services.assert_not_called()
