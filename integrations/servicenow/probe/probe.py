import re
from http import HTTPStatus
from typing import Any
from urllib.parse import urlencode

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.port_app_config.models import CUSTOM_KIND
from port_ocean.core.handlers.port_app_config.validators import (
    get_kind_probe_permissions,
)
from port_ocean.core.probe import ProbeCheckStatus, ProbeContext

from client import ServicenowClient
from exceptions import MissingCredentialsError
from initialize_client import initialize_client
from integration import ServiceNowPortAppConfig

# One batch stays well inside the Batch API's 30 second transaction quota.
# https://www.servicenow.com/docs/r/api-reference/rest-apis/batch-api.html
_BATCH_SIZE = 20
_TABLE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")
_PROBE_PARAMS = {
    "sysparm_limit": "1",
    "sysparm_fields": "sys_id",
    "sysparm_exclude_reference_link": "true",
}
_BATCH_PATH = "/api/now/v1/batch"
_AUTHENTICATION_FAILURE = (
    "Failed to verify ServiceNow authentication. "
    "Ensure the instance URL and credentials are valid."
)

# status code, or None when the batch reported the request as unserviced
_Status = int | None
Outcome = tuple[ProbeCheckStatus, str]


class ProbeRequestFailed(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class BatchApiUnavailable(Exception):
    """The Batch API itself is missing or forbidden. Table reads may still work."""


def _table_path(table: str) -> str:
    return f"/api/now/table/{table}?{urlencode(_PROBE_PARAMS)}"


def _is_table_name(value: str) -> bool:
    return _TABLE_NAME_PATTERN.fullmatch(value) is not None


class ServiceNowPermissionProbe:
    """Verifies the credentials can read each ServiceNow table kind.

    ServiceNow has no permissions API that answers every table at once. The
    probe sends one Table API read per kind (``sysparm_limit=1``, ``sys_id``
    only) inside a single Batch API call, and does not retry. A rejected
    token, an unreachable instance, or a login rejected for every table fails
    the probe. One table's status never does: ``401`` on a single table is
    unknown, and ``403`` or ``404`` fails only that kind. The Batch API is
    skipped, and each table is read on its own, only when the batch endpoint
    itself is unavailable.
    """

    def __init__(self, context: ProbeContext) -> None:
        self.context = context
        self._kind_tables = get_kind_probe_permissions(ServiceNowPortAppConfig)

    async def run(self) -> None:
        try:
            client = initialize_client(
                servicenow_url=ocean.integration_config["servicenow_url"],
                client_id=ocean.integration_config.get("servicenow_client_id"),
                client_secret=ocean.integration_config.get("servicenow_client_secret"),
                username=ocean.integration_config.get("servicenow_username"),
                password=ocean.integration_config.get("servicenow_password"),
            )
        except MissingCredentialsError as error:
            await self.context.fail(str(error))
            return
        except KeyError:
            await self.context.fail(
                "ServiceNow instance URL is required to verify the connection."
            )
            return

        try:
            outcomes = await self._probe_kinds(client)
        except ProbeRequestFailed as error:
            await self.context.fail(error.message)
            return

        reported_kinds = self.context.available_kinds
        self.context.available_kinds = [
            kind for kind in reported_kinds if kind != CUSTOM_KIND
        ]
        try:
            checks = await self.context.setup_unscoped_checks()
        finally:
            self.context.available_kinds = reported_kinds
        for check in checks:
            outcome = outcomes.get(check.kind)
            if outcome is None:
                check.status = ProbeCheckStatus.UNKNOWN
                check.message = f"No access check is defined for {check.kind}."
                continue
            check.status, check.message = outcome
        await self.context.update_progress()

    async def _probe_kinds(self, client: ServicenowClient) -> dict[str, Outcome]:
        outcomes: dict[str, Outcome] = {}
        tables_by_kind: dict[str, str] = {}
        for kind in self.context.available_kinds:
            if kind == CUSTOM_KIND:
                continue
            tables = self._kind_tables.get(kind, ())
            if len(tables) != 1:
                outcomes[kind] = (
                    ProbeCheckStatus.UNKNOWN,
                    f"No access check is defined for {kind}.",
                )
                continue
            table = tables[0]
            if not _is_table_name(table):
                outcomes[kind] = (
                    ProbeCheckStatus.UNKNOWN,
                    f"{table} is not a ServiceNow table name, "
                    "so access could not be verified.",
                )
                continue
            tables_by_kind[kind] = table

        if not tables_by_kind:
            return outcomes

        statuses = await self._probe_tables(
            client, list(dict.fromkeys(tables_by_kind.values()))
        )
        for kind, table in tables_by_kind.items():
            outcomes[kind] = _outcome_for_status(table, statuses.get(table))
        return outcomes

    async def _probe_tables(
        self, client: ServicenowClient, tables: list[str]
    ) -> dict[str, _Status]:
        statuses: dict[str, _Status] = {}
        for offset in range(0, len(tables), _BATCH_SIZE):
            chunk = tables[offset : offset + _BATCH_SIZE]
            try:
                serviced, unserviced = await self._send_batch(client, chunk)
            except BatchApiUnavailable:
                logger.info(
                    "ServiceNow Batch API is unavailable; "
                    "checking each table separately"
                )
                for table in chunk:
                    statuses[table] = await self._probe_table(client, table)
                continue

            statuses.update(serviced)
            if not unserviced:
                continue
            logger.info(
                f"Retrying {len(unserviced)} ServiceNow table checks "
                "that the batch did not finish"
            )
            try:
                retried, still_unserviced = await self._send_batch(client, unserviced)
            except BatchApiUnavailable:
                for table in unserviced:
                    statuses[table] = await self._probe_table(client, table)
                continue
            statuses.update(retried)
            for table in still_unserviced:
                statuses[table] = None
        if _login_rejected(statuses, tables):
            raise ProbeRequestFailed(_AUTHENTICATION_FAILURE)
        return statuses

    async def _send_batch(
        self, client: ServicenowClient, tables: list[str]
    ) -> tuple[dict[str, _Status], list[str]]:
        base_url = client.servicenow_url.rstrip("/")
        try:
            response = await client.make_request(
                f"{base_url}{_BATCH_PATH}",
                method="POST",
                json_data={
                    "batch_request_id": "port-ocean-probe",
                    "rest_requests": [
                        {
                            "id": table,
                            "method": "GET",
                            "url": _table_path(table),
                            "exclude_response_headers": True,
                            "headers": [
                                {"name": "Accept", "value": "application/json"}
                            ],
                        }
                        for table in tables
                    ],
                },
                skip_retry=True,
            )
        except httpx.HTTPStatusError as error:
            raise ProbeRequestFailed(
                _auth_status_message(error.response.status_code)
            ) from error
        except httpx.RequestError as error:
            raise ProbeRequestFailed(
                "ServiceNow could not be reached while verifying authentication: "
                f"{error}"
            ) from error

        if response is None:
            raise ProbeRequestFailed(
                "ServiceNow returned an empty response while verifying the connection, "
                "so access could not be verified."
            )
        if response.status_code in (HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND):
            raise BatchApiUnavailable()
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            raise ProbeRequestFailed(_AUTHENTICATION_FAILURE)
        if response.status_code >= HTTPStatus.BAD_REQUEST:
            return {table: response.status_code for table in tables}, []
        return _parse_batch_response(response, tables)

    async def _probe_table(self, client: ServicenowClient, table: str) -> int:
        base_url = client.servicenow_url.rstrip("/")
        try:
            response = await client.make_request(
                f"{base_url}/api/now/table/{table}",
                params=dict(_PROBE_PARAMS),
                method="GET",
                skip_retry=True,
            )
        except httpx.HTTPStatusError as error:
            raise ProbeRequestFailed(
                _auth_status_message(error.response.status_code)
            ) from error
        except httpx.RequestError as error:
            raise ProbeRequestFailed(
                "ServiceNow could not be reached while verifying authentication: "
                f"{error}"
            ) from error

        if response is None:
            raise ProbeRequestFailed(
                "ServiceNow returned an empty response while verifying the connection, "
                "so access could not be verified."
            )
        return response.status_code


def _auth_status_message(status_code: int) -> str:
    if status_code in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        return _AUTHENTICATION_FAILURE
    if status_code == HTTPStatus.NOT_FOUND:
        return (
            "Could not find the ServiceNow instance at the configured URL. "
            "Ensure the instance URL is correct."
        )
    return (
        f"ServiceNow returned HTTP {status_code} while verifying the connection, "
        "so access could not be verified."
    )


def _outcome_for_status(table: str, status_code: _Status) -> Outcome:
    if status_code is None:
        return (
            ProbeCheckStatus.UNKNOWN,
            f"ServiceNow did not finish the access check for the {table} table, "
            "so access could not be verified.",
        )
    if status_code == HTTPStatus.UNAUTHORIZED:
        return (
            ProbeCheckStatus.UNKNOWN,
            f"ServiceNow rejected authentication while checking the {table} table, "
            "so access could not be verified.",
        )
    if status_code == HTTPStatus.OK:
        return (
            ProbeCheckStatus.SUCCESS,
            f"Read access to the {table} table verified.",
        )
    if status_code == HTTPStatus.FORBIDDEN:
        return (
            ProbeCheckStatus.FAILURE,
            f"Cannot read the {table} table. The user needs read access to this "
            "table, and web service access must be allowed for it.",
        )
    if status_code in (HTTPStatus.BAD_REQUEST, HTTPStatus.NOT_FOUND):
        return (
            ProbeCheckStatus.FAILURE,
            f"The {table} table was not found or is not exposed to the Table API.",
        )
    return (
        ProbeCheckStatus.UNKNOWN,
        f"GET /api/now/table/{table} returned HTTP {status_code}, "
        "so access could not be verified.",
    )


def _login_rejected(statuses: dict[str, _Status], tables: list[str]) -> bool:
    """True only when every table was answered with 401.

    One 401 beside a real table result means that table could not be checked.
    It does not mean the login failed for the whole probe.
    """
    return bool(tables) and all(
        statuses.get(table) == HTTPStatus.UNAUTHORIZED for table in tables
    )


def _parse_batch_response(
    response: httpx.Response, requested: list[str]
) -> tuple[dict[str, _Status], list[str]]:
    try:
        payload = response.json()
    except ValueError:
        return {table: None for table in requested}, []
    if not isinstance(payload, dict):
        return {table: None for table in requested}, []

    serviced_raw = payload.get("serviced_requests")
    if not isinstance(serviced_raw, list):
        return {table: None for table in requested}, []

    serviced: dict[str, _Status] = {}
    for item in serviced_raw:
        parsed = _serviced_item(item)
        if parsed is None:
            continue
        table, status_code = parsed
        serviced[table] = status_code

    unserviced = [
        table
        for table in _unserviced_ids(payload.get("unserviced_requests"))
        if table in requested and table not in serviced
    ]
    for table in requested:
        if table not in serviced and table not in unserviced:
            unserviced.append(table)
    return serviced, unserviced


def _serviced_item(item: Any) -> tuple[str, int] | None:
    if not isinstance(item, dict):
        return None
    table = item.get("id")
    status_code = item.get("status_code")
    if not isinstance(table, str) or isinstance(status_code, bool):
        return None
    if not isinstance(status_code, int):
        return None
    return table, status_code


def _unserviced_ids(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    ids: list[str] = []
    for item in raw:
        if isinstance(item, str):
            ids.append(item)
        elif isinstance(item, dict) and isinstance(item.get("id"), str):
            ids.append(item["id"])
    return ids
