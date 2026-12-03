from typing import Any

import pytest
from port_ocean.core.probe import ProbeCheckStatus, ProbeContext, ProbeStatus

from clients.pagerduty import PagerDutyClient, PagerDutyEndpointNotFoundError
from probe.probe import PagerDutyPermissionProbe
from tests.probe.conftest import ALL_KINDS, http_status_error, request_error


def statuses(context: ProbeContext) -> dict[str, ProbeCheckStatus]:
    return {check.kind: check.status for check in context.checks}


@pytest.mark.asyncio
async def test_each_kind_is_checked_once_and_succeeds(
    probe_context: ProbeContext, set_client: Any
) -> None:
    check = set_client({})

    await PagerDutyPermissionProbe(probe_context).run()

    assert sorted(call.args[0] for call in check.await_args_list) == sorted(ALL_KINDS)
    assert set(statuses(probe_context).values()) == {ProbeCheckStatus.SUCCESS}
    assert all(c.scopes == {} for c in probe_context.checks)
    assert probe_context.status is ProbeStatus.IN_PROGRESS


@pytest.mark.asyncio
async def test_only_selected_kinds_are_requested(
    probe_context: ProbeContext, set_client: Any
) -> None:
    check = set_client({})
    probe_context.available_kinds = ["services"]

    await PagerDutyPermissionProbe(probe_context).run()

    check.assert_awaited_once_with("services")


@pytest.mark.asyncio
async def test_forbidden_kind_fails_only_that_kind(
    probe_context: ProbeContext, set_client: Any
) -> None:
    set_client({"incidents": http_status_error(403, "incidents")})

    await PagerDutyPermissionProbe(probe_context).run()

    result = statuses(probe_context)
    assert result.pop("incidents") is ProbeCheckStatus.FAILURE
    assert set(result.values()) == {ProbeCheckStatus.SUCCESS}
    incidents = next(c for c in probe_context.checks if c.kind == "incidents")
    assert incidents.message == "Missing permission(s): incidents.read"
    assert probe_context.status is ProbeStatus.IN_PROGRESS


@pytest.mark.asyncio
async def test_unauthorized_fails_the_probe_after_one_request(
    probe_context: ProbeContext, set_client: Any
) -> None:
    check = set_client({endpoint: http_status_error(401) for endpoint in ALL_KINDS})

    await PagerDutyPermissionProbe(probe_context).run()

    check.assert_awaited_once_with("services")
    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message is not None
    assert probe_context.message.startswith(
        "Failed to verify PagerDuty authentication: the API token was rejected."
    )
    assert probe_context.checks == []


@pytest.mark.asyncio
async def test_unauthorized_after_the_first_request_fails_the_probe(
    probe_context: ProbeContext, set_client: Any
) -> None:
    set_client({"oncalls": http_status_error(401, "oncalls")})

    await PagerDutyPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED


@pytest.mark.asyncio
async def test_unreachable_pagerduty_fails_the_probe_after_one_request(
    probe_context: ProbeContext, set_client: Any
) -> None:
    check = set_client({"services": request_error()})

    await PagerDutyPermissionProbe(probe_context).run()

    check.assert_awaited_once_with("services")
    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message is not None
    assert probe_context.message == (
        "PagerDuty could not be reached while verifying authentication: "
        "connection failed"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [429, 500, 503])
async def test_failed_authentication_request_fails_the_probe(
    probe_context: ProbeContext, set_client: Any, status_code: int
) -> None:
    check = set_client({"services": http_status_error(status_code)})

    await PagerDutyPermissionProbe(probe_context).run()

    check.assert_awaited_once_with("services")
    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message is not None
    assert probe_context.message.startswith("Could not verify the connection")
    assert probe_context.checks == []


@pytest.mark.asyncio
async def test_authentication_request_goes_first(
    probe_context: ProbeContext, set_client: Any
) -> None:
    check = set_client({})
    probe_context.available_kinds = ["incidents", "services"]

    await PagerDutyPermissionProbe(probe_context).run()

    assert check.await_args_list[0].args[0] == "incidents"


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [429, 500, 503])
async def test_transient_status_is_unknown(
    probe_context: ProbeContext, set_client: Any, status_code: int
) -> None:
    set_client({"schedules": http_status_error(status_code, "schedules")})

    await PagerDutyPermissionProbe(probe_context).run()

    assert statuses(probe_context)["schedules"] is ProbeCheckStatus.UNKNOWN
    assert probe_context.status is ProbeStatus.IN_PROGRESS


@pytest.mark.asyncio
async def test_network_error_is_unknown(
    probe_context: ProbeContext, set_client: Any
) -> None:
    set_client({"oncalls": request_error()})

    await PagerDutyPermissionProbe(probe_context).run()

    assert statuses(probe_context)["oncalls"] is ProbeCheckStatus.UNKNOWN
    check = next(c for c in probe_context.checks if c.kind == "oncalls")
    assert check.message is not None
    assert "could not be reached" in check.message


@pytest.mark.asyncio
async def test_unmapped_kind_is_unknown(
    probe_context: ProbeContext, set_client: Any
) -> None:
    check = set_client({})
    probe_context.available_kinds = ["somethingNew"]

    await PagerDutyPermissionProbe(probe_context).run()

    check.assert_not_awaited()
    assert statuses(probe_context) == {"somethingNew": ProbeCheckStatus.UNKNOWN}


@pytest.mark.asyncio
async def test_wrong_api_url_fails_the_probe_after_one_request(
    probe_context: ProbeContext, set_client: Any
) -> None:
    check = set_client({"services": PagerDutyEndpointNotFoundError("services")})

    await PagerDutyPermissionProbe(probe_context).run()

    check.assert_awaited_once_with("services")
    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message is not None
    assert "API URL is correct" in probe_context.message
    assert probe_context.checks == []


@pytest.mark.asyncio
async def test_not_found_endpoint_after_authentication_is_unknown_for_that_kind(
    probe_context: ProbeContext, set_client: Any
) -> None:
    set_client({"incidents": PagerDutyEndpointNotFoundError("incidents")})

    await PagerDutyPermissionProbe(probe_context).run()

    result = statuses(probe_context)
    assert result.pop("incidents") is ProbeCheckStatus.UNKNOWN
    assert set(result.values()) == {ProbeCheckStatus.SUCCESS}
    assert probe_context.status is ProbeStatus.IN_PROGRESS


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("setting", "name"), [("token", "API token"), ("api_url", "API URL")]
)
async def test_missing_configuration_fails_the_probe(
    probe_context: ProbeContext,
    monkeypatch: pytest.MonkeyPatch,
    setting: str,
    name: str,
) -> None:
    def missing() -> None:
        raise KeyError(setting)

    monkeypatch.setattr(PagerDutyClient, "from_ocean_configuration", missing)

    await PagerDutyPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == (
        f"PagerDuty {name} is not configured. Set it in the integration config."
    )
    assert probe_context.checks == []
