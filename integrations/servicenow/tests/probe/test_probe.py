from http import HTTPStatus
from unittest.mock import MagicMock

import httpx
import pytest
from port_ocean.core.handlers.port_app_config.models import CUSTOM_KIND
from port_ocean.core.probe import ProbeCheckStatus, ProbeContext, ProbeStatus

from exceptions import MissingCredentialsError
from integration import ObjectKind
from probe.probe import ServiceNowPermissionProbe
from tests.probe.conftest import batch_response, http_status_error, table_response

TABLE_KINDS = [
    ObjectKind.INCIDENT,
    ObjectKind.USER_GROUP,
    ObjectKind.SERVICE_CATALOG,
    ObjectKind.VULNERABILITY,
    ObjectKind.RELEASE_PROJECT,
]


def _checks(context: ProbeContext) -> dict[str, ProbeCheckStatus]:
    return {check.kind: check.status for check in context.checks}


@pytest.mark.asyncio
async def test_probe_reads_every_table_in_one_batch(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.return_value = batch_response(
        {kind: HTTPStatus.OK for kind in TABLE_KINDS}
    )
    probe_context.available_kinds = [*TABLE_KINDS, CUSTOM_KIND]

    await ServiceNowPermissionProbe(probe_context).run()

    probe_client.send_probe_request.assert_awaited_once()
    method, url = probe_client.send_probe_request.await_args.args
    assert method == "POST"
    assert url == "https://test-instance.service-now.com/api/now/v1/batch"
    body = probe_client.send_probe_request.await_args.kwargs["json_data"]
    requests = body["rest_requests"]
    assert [item["id"] for item in requests] == list(TABLE_KINDS)
    assert requests[0]["exclude_response_headers"] is True
    assert requests[0]["url"] == (
        "/api/now/table/incident?sysparm_limit=1&sysparm_fields=sys_id"
        "&sysparm_exclude_reference_link=true"
    )
    expected: dict[str, ProbeCheckStatus] = {
        kind: ProbeCheckStatus.SUCCESS for kind in TABLE_KINDS
    }
    expected[CUSTOM_KIND] = ProbeCheckStatus.UNKNOWN
    assert _checks(probe_context) == expected
    incident = next(
        check for check in probe_context.checks if check.kind == ObjectKind.INCIDENT
    )
    assert incident.message == "Read access to the incident table verified."


@pytest.mark.asyncio
async def test_probe_reports_each_table_status_from_the_batch(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.return_value = batch_response(
        {
            ObjectKind.INCIDENT: HTTPStatus.OK,
            ObjectKind.USER_GROUP: HTTPStatus.FORBIDDEN,
            ObjectKind.SERVICE_CATALOG: HTTPStatus.NOT_FOUND,
            ObjectKind.VULNERABILITY: HTTPStatus.BAD_REQUEST,
            ObjectKind.RELEASE_PROJECT: HTTPStatus.TOO_MANY_REQUESTS,
        }
    )
    probe_context.available_kinds = list(TABLE_KINDS)

    await ServiceNowPermissionProbe(probe_context).run()

    probe_client.send_probe_request.assert_awaited_once()
    by_kind = {check.kind: check for check in probe_context.checks}
    assert by_kind[ObjectKind.INCIDENT].status is ProbeCheckStatus.SUCCESS
    assert by_kind[ObjectKind.USER_GROUP].status is ProbeCheckStatus.FAILURE
    assert by_kind[ObjectKind.USER_GROUP].message == (
        "Cannot read the sys_user_group table. The user needs read access to "
        "this table, and web service access must be allowed for it."
    )
    assert by_kind[ObjectKind.SERVICE_CATALOG].message == (
        "The sc_catalog table was not found or is not exposed to the Table API."
    )
    assert by_kind[ObjectKind.VULNERABILITY].message == (
        "The sn_vul_vulnerable_item table was not found or is not exposed to "
        "the Table API."
    )
    assert by_kind[ObjectKind.RELEASE_PROJECT].status is ProbeCheckStatus.UNKNOWN
    assert by_kind[ObjectKind.RELEASE_PROJECT].message == (
        "GET /api/now/table/release_project returned HTTP 429, "
        "so access could not be verified."
    )


@pytest.mark.asyncio
async def test_probe_fails_when_the_batch_rejects_credentials(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.return_value = batch_response(
        {}, status_code=HTTPStatus.UNAUTHORIZED
    )
    probe_context.available_kinds = [ObjectKind.INCIDENT]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == (
        "Failed to verify ServiceNow authentication. "
        "Ensure the instance URL and credentials are valid."
    )


@pytest.mark.asyncio
async def test_probe_fails_when_every_table_rejects_authentication(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.return_value = batch_response(
        {
            ObjectKind.INCIDENT: HTTPStatus.UNAUTHORIZED,
            ObjectKind.USER_GROUP: HTTPStatus.UNAUTHORIZED,
        }
    )
    probe_context.available_kinds = [ObjectKind.INCIDENT, ObjectKind.USER_GROUP]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == (
        "Failed to verify ServiceNow authentication. "
        "Ensure the instance URL and credentials are valid."
    )


@pytest.mark.asyncio
async def test_probe_keeps_other_kinds_when_one_table_is_unauthorized(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.return_value = batch_response(
        {
            ObjectKind.INCIDENT: HTTPStatus.UNAUTHORIZED,
            ObjectKind.USER_GROUP: HTTPStatus.OK,
        }
    )
    probe_context.available_kinds = [ObjectKind.INCIDENT, ObjectKind.USER_GROUP]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is not ProbeStatus.FAILED
    assert _checks(probe_context) == {
        ObjectKind.INCIDENT: ProbeCheckStatus.UNKNOWN,
        ObjectKind.USER_GROUP: ProbeCheckStatus.SUCCESS,
    }


@pytest.mark.asyncio
async def test_probe_fails_when_the_token_request_is_rejected(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.side_effect = http_status_error(
        HTTPStatus.UNAUTHORIZED
    )
    probe_context.available_kinds = [ObjectKind.INCIDENT]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == (
        "Failed to verify ServiceNow authentication. "
        "Ensure the instance URL and credentials are valid."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "message"),
    [
        (
            HTTPStatus.NOT_FOUND,
            "Could not find the ServiceNow instance at the configured URL, "
            "please ensure the instance URL is correct.",
        ),
        (
            HTTPStatus.INTERNAL_SERVER_ERROR,
            "Could not verify the connection to ServiceNow. "
            "Ensure the instance URL is correct and that ServiceNow is reachable.",
        ),
    ],
)
async def test_probe_explains_other_token_request_failures(
    probe_client: MagicMock,
    probe_context: ProbeContext,
    status: HTTPStatus,
    message: str,
) -> None:
    probe_client.send_probe_request.side_effect = http_status_error(status)
    probe_context.available_kinds = [ObjectKind.INCIDENT]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == message


@pytest.mark.asyncio
async def test_probe_fails_when_servicenow_is_unreachable(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    error = httpx.ConnectError("connection refused")
    probe_client.send_probe_request.side_effect = error
    probe_context.available_kinds = [ObjectKind.INCIDENT]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == (
        "ServiceNow could not be reached while verifying authentication: "
        "connection refused"
    )
    assert probe_context.checks == []


@pytest.mark.asyncio
async def test_probe_marks_tables_unknown_when_the_batch_returns_a_server_error(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.return_value = batch_response(
        {}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR
    )
    probe_context.available_kinds = [ObjectKind.INCIDENT, ObjectKind.USER_GROUP]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is not ProbeStatus.FAILED
    assert _checks(probe_context) == {
        ObjectKind.INCIDENT: ProbeCheckStatus.UNKNOWN,
        ObjectKind.USER_GROUP: ProbeCheckStatus.UNKNOWN,
    }


@pytest.mark.asyncio
async def test_probe_falls_back_to_one_read_per_table_when_batch_is_missing(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.side_effect = [
        batch_response({}, status_code=HTTPStatus.NOT_FOUND),
        table_response(HTTPStatus.OK),
        table_response(HTTPStatus.FORBIDDEN),
    ]
    probe_context.available_kinds = [ObjectKind.INCIDENT, ObjectKind.USER_GROUP]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_client.send_probe_request.await_count == 3
    table_calls = probe_client.send_probe_request.await_args_list[1:]
    assert [call.args[0] for call in table_calls] == ["GET", "GET"]
    assert table_calls[0].args[1].endswith("/api/now/table/incident")
    assert table_calls[0].kwargs["params"]["sysparm_limit"] == "1"
    assert table_calls[0].kwargs["params"]["sysparm_fields"] == "sys_id"
    assert _checks(probe_context) == {
        ObjectKind.INCIDENT: ProbeCheckStatus.SUCCESS,
        ObjectKind.USER_GROUP: ProbeCheckStatus.FAILURE,
    }


@pytest.mark.asyncio
async def test_probe_retries_only_tables_the_batch_did_not_finish(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.side_effect = [
        batch_response(
            {ObjectKind.INCIDENT: HTTPStatus.OK},
            unserviced=[ObjectKind.USER_GROUP],
        ),
        batch_response({ObjectKind.USER_GROUP: HTTPStatus.FORBIDDEN}),
    ]
    probe_context.available_kinds = [ObjectKind.INCIDENT, ObjectKind.USER_GROUP]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_client.send_probe_request.await_count == 2
    retry_ids = [
        item["id"]
        for item in probe_client.send_probe_request.await_args_list[1].kwargs[
            "json_data"
        ]["rest_requests"]
    ]
    assert retry_ids == [ObjectKind.USER_GROUP]
    by_kind = {check.kind: check for check in probe_context.checks}
    assert by_kind[ObjectKind.INCIDENT].status is ProbeCheckStatus.SUCCESS
    assert by_kind[ObjectKind.USER_GROUP].status is ProbeCheckStatus.FAILURE


@pytest.mark.asyncio
async def test_probe_marks_a_table_unknown_when_the_retry_is_still_unserviced(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.side_effect = [
        batch_response({}, unserviced=[ObjectKind.INCIDENT]),
        batch_response({}, unserviced=[ObjectKind.INCIDENT]),
    ]
    probe_context.available_kinds = [ObjectKind.INCIDENT]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_client.send_probe_request.await_count == 2
    assert probe_context.checks[0].status is ProbeCheckStatus.UNKNOWN
    assert probe_context.checks[0].message == (
        "ServiceNow did not finish the access check for the incident table, "
        "so access could not be verified."
    )


@pytest.mark.asyncio
async def test_probe_marks_tables_unknown_on_an_unexpected_batch_body(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    request = httpx.Request(
        "POST", "https://test-instance.service-now.com/api/now/v1/batch"
    )
    probe_client.send_probe_request.return_value = httpx.Response(
        200, request=request, json=["not-an-object"]
    )
    probe_context.available_kinds = [ObjectKind.INCIDENT]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is not ProbeStatus.FAILED
    assert probe_context.checks[0].status is ProbeCheckStatus.UNKNOWN
    assert probe_context.checks[0].message == (
        "ServiceNow did not finish the access check for the incident table, "
        "so access could not be verified."
    )


@pytest.mark.asyncio
async def test_probe_fails_when_a_fallback_read_rejects_credentials(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_client.send_probe_request.side_effect = [
        batch_response({}, status_code=HTTPStatus.FORBIDDEN),
        table_response(HTTPStatus.UNAUTHORIZED),
    ]
    probe_context.available_kinds = [ObjectKind.INCIDENT]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == (
        "Failed to verify ServiceNow authentication. "
        "Ensure the instance URL and credentials are valid."
    )


@pytest.mark.asyncio
async def test_probe_does_not_call_servicenow_for_a_custom_kind_only(
    probe_client: MagicMock, probe_context: ProbeContext
) -> None:
    probe_context.available_kinds = [CUSTOM_KIND]

    await ServiceNowPermissionProbe(probe_context).run()

    probe_client.send_probe_request.assert_not_awaited()
    assert _checks(probe_context) == {CUSTOM_KIND: ProbeCheckStatus.UNKNOWN}


@pytest.mark.asyncio
async def test_probe_fails_when_credentials_are_missing(
    monkeypatch: pytest.MonkeyPatch, probe_context: ProbeContext
) -> None:
    monkeypatch.setattr(
        "probe.probe.initialize_client",
        MagicMock(side_effect=MissingCredentialsError("missing credentials")),
    )
    probe_context.available_kinds = [ObjectKind.INCIDENT]

    await ServiceNowPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == "missing credentials"
    assert probe_context.checks == []
