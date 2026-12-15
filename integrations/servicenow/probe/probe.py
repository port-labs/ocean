from http import HTTPStatus
from urllib.parse import urlencode

import httpx
from port_ocean.context.ocean import ocean
from port_ocean.core.probe import ProbeCheckStatus, ProbeContext
from pydantic import BaseModel, Field, StrictInt, StrictStr, ValidationError

from client import ServicenowClient
from exceptions import MissingCredentialsError
from initialize_client import initialize_client
from probe.permissions import (
    AUTHENTICATION_FAILURE,
    ServiceNowKindPermissionVerdict,
    authentication_failure_message,
)

# One batch stays well inside the Batch API's 30 second transaction quota.
# https://www.servicenow.com/docs/r/api-reference/rest-apis/batch-api.html
_BATCH_SIZE = 20
_PROBE_PARAMS = {
    "sysparm_limit": "1",
    "sysparm_fields": "sys_id",
    "sysparm_exclude_reference_link": "true",
}
_BATCH_PATH = "/api/now/v1/batch"
# Core table used for the single request that validates the credentials.
_AUTH_CHECK_TABLE = "sys_user"

# status code, or None when the batch reported the request as unserviced
_Status = int | None


class ProbeRequestFailed(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _table_path(table: str) -> str:
    return f"/api/now/table/{table}?{urlencode(_PROBE_PARAMS)}"


class BatchRestHeader(BaseModel):
    name: str
    value: str


class BatchRestRequest(BaseModel):
    id: str
    method: str
    url: str
    exclude_response_headers: bool = True
    headers: list[BatchRestHeader] = Field(default_factory=list)


class BatchRequest(BaseModel):
    batch_request_id: str
    rest_requests: list[BatchRestRequest]


class ServicedRequest(BaseModel):
    id: StrictStr
    status_code: StrictInt


class BatchResponse(BaseModel):
    serviced_requests: list[ServicedRequest]


class ServiceNowPermissionProbe:
    """Verifies the credentials can read each ServiceNow table kind.

    ServiceNow has no permissions API that answers every table at once. The
    probe sends one Table API read per kind (``sysparm_limit=1``, ``sys_id``
    only) inside a Batch API call, and does not retry. A rejected
    token, an unreachable instance, or a login rejected for every table fails
    the probe. One table's status never does: ``401`` on a single table is
    unknown, and ``403`` or ``404`` fails only that kind. If the batch call
    itself fails or leaves a table unserviced, that kind is unknown.
    """

    def __init__(self, context: ProbeContext) -> None:
        self.context = context
        self.permission_verdict = ServiceNowKindPermissionVerdict()

    async def run(self) -> None:
        try:
            client = initialize_client(
                servicenow_url=ocean.integration_config.get("servicenow_url", ""),
                client_id=ocean.integration_config.get("servicenow_client_id"),
                client_secret=ocean.integration_config.get("servicenow_client_secret"),
                username=ocean.integration_config.get("servicenow_username"),
                password=ocean.integration_config.get("servicenow_password"),
            )
        except MissingCredentialsError as error:
            await self.context.fail(str(error))
            return

        try:
            await self._verify_authentication(client)
        except ProbeRequestFailed as error:
            await self.context.fail(error.message)
            return

        checks = await self.context.setup_unscoped_checks()
        required = list(
            dict.fromkeys(
                table
                for kind in self.context.available_kinds
                for table in self.permission_verdict.kind_permissions.get(kind, ())
            )
        )
        try:
            statuses = await self._probe_tables(client, required) if required else {}
        except ProbeRequestFailed as error:
            await self.context.fail(error.message)
            return

        permissions: dict[str, bool] = {}
        unverified: dict[str, str] = {}
        for table in required:
            granted, reason = _read_access(table, statuses.get(table))
            if granted is None:
                unverified[table] = reason
            else:
                permissions[table] = granted

        for check in checks:
            needed = self.permission_verdict.kind_permissions.get(check.kind, ())
            reasons = [unverified[table] for table in needed if table in unverified]
            if reasons:
                check.status = ProbeCheckStatus.UNKNOWN
                check.message = " ".join(reasons)
            else:
                check.status, check.message = self.permission_verdict.verdict(
                    check.kind, permissions
                )
        await self.context.update_progress()

    async def _verify_authentication(self, client: ServicenowClient) -> None:
        """Reads one row from a core table. Only a rejected login fails it.

        Fetching the token (OAuth) or sending the credentials (basic) happens
        here. Any status other than 401, even 403, means the login was accepted;
        per-table access is checked later.
        """
        status = await self._probe_table(client, _AUTH_CHECK_TABLE)
        if status == HTTPStatus.UNAUTHORIZED:
            raise ProbeRequestFailed(AUTHENTICATION_FAILURE)

    async def _probe_tables(
        self, client: ServicenowClient, tables: list[str]
    ) -> dict[str, _Status]:
        statuses: dict[str, _Status] = {}
        for offset in range(0, len(tables), _BATCH_SIZE):
            chunk = tables[offset : offset + _BATCH_SIZE]
            statuses.update(await self._send_batch(client, chunk))
        if _login_rejected(statuses, tables):
            raise ProbeRequestFailed(AUTHENTICATION_FAILURE)
        return statuses

    async def _send_batch(
        self, client: ServicenowClient, tables: list[str]
    ) -> dict[str, _Status]:
        base_url = client.servicenow_url.rstrip("/")
        try:
            response = await client.send_probe_request(
                "POST",
                f"{base_url}{_BATCH_PATH}",
                json_data=_build_batch_request(tables).model_dump(),
            )
        except httpx.HTTPStatusError as error:
            raise ProbeRequestFailed(
                authentication_failure_message(error.response.status_code)
            ) from error
        except httpx.RequestError as error:
            raise ProbeRequestFailed(
                "ServiceNow could not be reached while verifying authentication: "
                f"{error}"
            ) from error

        if response.status_code == HTTPStatus.UNAUTHORIZED:
            raise ProbeRequestFailed(AUTHENTICATION_FAILURE)
        if response.status_code >= HTTPStatus.BAD_REQUEST:
            # The batch itself failed, so no table was actually checked.
            return {table: None for table in tables}
        return _parse_batch_response(response, tables)

    async def _probe_table(self, client: ServicenowClient, table: str) -> int:
        base_url = client.servicenow_url.rstrip("/")
        try:
            response = await client.send_probe_request(
                "GET",
                f"{base_url}/api/now/table/{table}",
                params=dict(_PROBE_PARAMS),
            )
        except httpx.HTTPStatusError as error:
            raise ProbeRequestFailed(
                authentication_failure_message(error.response.status_code)
            ) from error
        except httpx.RequestError as error:
            raise ProbeRequestFailed(
                "ServiceNow could not be reached while verifying authentication: "
                f"{error}"
            ) from error

        return response.status_code


def _read_access(table: str, status_code: _Status) -> tuple[bool | None, str]:
    """Whether the table is readable, or None and why that couldn't be verified."""
    if status_code == HTTPStatus.OK:
        return True, ""
    if status_code in (
        HTTPStatus.FORBIDDEN,
        HTTPStatus.BAD_REQUEST,
        HTTPStatus.NOT_FOUND,
    ):
        return False, ""
    if status_code is None:
        return None, (
            f"ServiceNow did not finish the access check for the {table} table, "
            "so access couldn't be verified."
        )
    if status_code == HTTPStatus.UNAUTHORIZED:
        return None, (
            f"ServiceNow rejected authentication while checking the {table} "
            "table, so access couldn't be verified."
        )
    return None, (
        f"GET /api/now/table/{table} returned HTTP {status_code}, "
        "so access couldn't be verified."
    )


def _login_rejected(statuses: dict[str, _Status], tables: list[str]) -> bool:
    """True only when every table was answered with 401.

    One 401 beside a real table result means that table could not be checked.
    It does not mean the login failed for the whole probe.
    """
    return bool(tables) and all(
        statuses.get(table) == HTTPStatus.UNAUTHORIZED for table in tables
    )


def _build_batch_request(tables: list[str]) -> BatchRequest:
    return BatchRequest(
        batch_request_id="port-ocean-probe",
        rest_requests=[
            BatchRestRequest(
                id=table,
                method="GET",
                url=_table_path(table),
                headers=[BatchRestHeader(name="Accept", value="application/json")],
            )
            for table in tables
        ],
    )


def _parse_batch_response(
    response: httpx.Response, requested: list[str]
) -> dict[str, _Status]:
    try:
        batch = BatchResponse.model_validate_json(response.content)
    except ValidationError:
        return {table: None for table in requested}

    # Requests the batch left unserviced are absent from the response.
    serviced = {item.id: item.status_code for item in batch.serviced_requests}
    return {table: serviced.get(table) for table in requested}
