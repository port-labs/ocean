"""Which PagerDuty resources changed since a point in time.

Incidents: the list endpoint can only be filtered by creation time, so changes
are read from the account's log entries instead (every state change of an
incident is one entry). The ids found there are fetched one by one and checked
against the selector, because an incident fetched by id ignores the list filters.

Schedules, services and escalation policies: their list endpoints cannot be
filtered by update time either, so changes are read from the account's audit
trail (every create or update is one record). The ids found there are fetched
one by one, because a resource fetched by id ignores the list filters.
"""

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from port_ocean.utils.relative_time import months_ago, to_rfc3339
from port_ocean.utils.time import convert_str_to_utc_datetime
from pydantic.v1 import BaseModel, ValidationError

from integration import PagerdutyIncidentAPIQueryParams

if TYPE_CHECKING:
    from clients.pagerduty import PagerDutyClient

LOG_ENTRIES_ENDPOINT = "log_entries"
AUDIT_RECORDS_ENDPOINT = "audit/records"

# With no `since`, `until` or `date_range=all`, the incident list only covers
# the last month, so an older incident must not be sent by an incremental run.
DEFAULT_INCIDENT_WINDOW_MONTHS = 1

# The audit trail's `root_resource_types[]` value for the kinds read through it.
AUDIT_TRAIL_RESOURCE_TYPES = {
    "schedules": "schedules",
    "services": "services",
    "escalation_policies": "escalation_policies",
}

# List-only filters: the single-resource endpoints ignore them, so they are
# checked against each fetched resource instead.
LIST_ONLY_FILTERS = ("team_ids[]", "user_ids[]", "sort_by")

# `until` may not be more than 31 days after `since`.
MAX_AUDIT_RECORDS_WINDOW = timedelta(days=31)

# Log entries and audit records land a little after the change they record, so
# the window starts slightly before the point it was asked to start from.
# Re-reading a resource is harmless because the upsert is idempotent.
CHANGE_FEED_OVERLAP = timedelta(minutes=2)


class PagerDutyChangeFeedTooLargeError(Exception):
    """The window is more than the change feed can cover in one read."""


class PagerDutyChangeFeedUnavailableError(Exception):
    """The change feed answered with something other than a page of records or entries."""


class AuditRootResource(BaseModel):
    id: str | None = None


class AuditRecord(BaseModel):
    root_resource: AuditRootResource | None = None


class AuditRecordsPage(BaseModel):
    # Required, so an empty body (which is what a 404 comes back as) is rejected
    # instead of being read as "nothing changed".
    records: list[AuditRecord]
    next_cursor: str | None = None


class LogEntryIncident(BaseModel):
    id: str | None = None


class LogEntry(BaseModel):
    incident: LogEntryIncident | None = None


class LogEntriesPage(BaseModel):
    # Required, so an empty body (which is what a 404 comes back as) is rejected
    # instead of being read as "nothing changed".
    log_entries: list[LogEntry]
    more: bool = False


def build_single_incident_params(
    query_params: PagerdutyIncidentAPIQueryParams,
) -> dict[str, Any]:
    """The part of the list parameters that `GET /incidents/{id}` accepts."""
    if not query_params.include:
        return {}
    return {"include[]": list(query_params.include)}


async def get_incident_ids_changed_between(
    client: "PagerDutyClient",
    since: datetime,
    until: datetime,
    page_size: int,
    max_results: int,
) -> list[str]:
    """Ids of the incidents that have a log entry between `since` and `until`.

    Log entries cover the whole account, so this also finds edits to incidents
    that were resolved long ago. Raises `PagerDutyChangeFeedTooLargeError` when
    the window holds more entries than offset pagination can reach (`max_results`),
    and `PagerDutyChangeFeedUnavailableError` when a page of it cannot be read.
    """
    incident_ids: dict[str, None] = {}
    for offset in range(0, max_results, page_size):
        data = await client.send_api_request(
            endpoint=LOG_ENTRIES_ENDPOINT,
            query_params={
                "since": to_rfc3339(since),
                "until": to_rfc3339(until),
                # Only the entries that show the important changes to an incident,
                # which keeps the number of pages down.
                "is_overview": "true",
                "limit": page_size,
                "offset": offset,
            },
        )
        try:
            page = LogEntriesPage.parse_obj(data)
        except ValidationError as err:
            raise PagerDutyChangeFeedUnavailableError(
                f"Unexpected log entries response: {err}"
            ) from err
        for entry in page.log_entries:
            if entry.incident and entry.incident.id:
                incident_ids[entry.incident.id] = None
        if not page.more:
            return list(incident_ids)

    raise PagerDutyChangeFeedTooLargeError(
        f"More than {max_results} log entries between {since} and {until}"
    )


def incident_matches_query_params(
    incident: dict[str, Any],
    query_params: PagerdutyIncidentAPIQueryParams,
) -> bool:
    """Whether the list endpoint would have returned `incident` for `query_params`."""
    if query_params.statuses and incident.get("status") not in query_params.statuses:
        return False
    if query_params.urgencies and incident.get("urgency") not in query_params.urgencies:
        return False
    if (
        query_params.incident_key
        and incident.get("incident_key") != query_params.incident_key
    ):
        return False
    service_id = (incident.get("service") or {}).get("id")
    if query_params.service_ids and service_id not in query_params.service_ids:
        return False
    team_ids = {team.get("id") for team in incident.get("teams") or []}
    if query_params.team_ids and not team_ids & set(query_params.team_ids):
        return False
    assignee_ids = {
        (assignment.get("assignee") or {}).get("id")
        for assignment in incident.get("assignments") or []
    }
    if query_params.user_ids and not assignee_ids & set(query_params.user_ids):
        return False
    return _created_in_query_window(incident, query_params)


def _created_in_query_window(
    incident: dict[str, Any],
    query_params: PagerdutyIncidentAPIQueryParams,
) -> bool:
    # `date_range=all` turns the window off.
    if query_params.date_range == "all" or not incident.get("created_at"):
        return True
    created_at = convert_str_to_utc_datetime(incident["created_at"])
    if not query_params.since and not query_params.until:
        return created_at >= months_ago(DEFAULT_INCIDENT_WINDOW_MONTHS)
    if query_params.since and created_at < convert_str_to_utc_datetime(
        query_params.since
    ):
        return False
    if query_params.until and created_at > convert_str_to_utc_datetime(
        query_params.until
    ):
        return False
    return True


async def get_resource_ids_changed_between(
    client: "PagerDutyClient",
    resource_type: str,
    since: datetime,
    until: datetime,
    page_size: int,
) -> list[str]:
    """Ids of the `resource_type` resources the audit trail shows created or updated in the window.

    Raises `PagerDutyChangeFeedTooLargeError` when the window is longer than the audit
    trail can be read in one request, and `PagerDutyChangeFeedUnavailableError` when a
    page of it cannot be read.
    """
    if until - since > MAX_AUDIT_RECORDS_WINDOW:
        raise PagerDutyChangeFeedTooLargeError(
            f"The audit trail can be read {MAX_AUDIT_RECORDS_WINDOW.days} days at a time, "
            f"asked for {since} to {until}"
        )

    resource_ids: dict[str, None] = {}
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {
            "since": to_rfc3339(since),
            "until": to_rfc3339(until),
            "root_resource_types[]": [resource_type],
            "actions[]": ["create", "update"],
            "limit": page_size,
        }
        if cursor:
            params["cursor"] = cursor
        data = await client.send_api_request(
            endpoint=AUDIT_RECORDS_ENDPOINT, query_params=params
        )
        try:
            page = AuditRecordsPage.parse_obj(data)
        except ValidationError as err:
            raise PagerDutyChangeFeedUnavailableError(
                f"Unexpected audit records response: {err}"
            ) from err
        for record in page.records:
            if record.root_resource and record.root_resource.id:
                resource_ids[record.root_resource.id] = None
        if not (cursor := page.next_cursor):
            return list(resource_ids)


def resource_matches_list_filters(
    resource: dict[str, Any], request_params: dict[str, Any] | None
) -> bool:
    """Whether a resource fetched by id passes the selector's `team_ids` / `user_ids`."""
    if not request_params:
        return True
    if team_ids := request_params.get("team_ids[]"):
        if not {team.get("id") for team in resource.get("teams") or []} & set(team_ids):
            return False
    if user_ids := request_params.get("user_ids[]"):
        targets = {
            target.get("id")
            for rule in resource.get("escalation_rules") or []
            for target in rule.get("targets") or []
        }
        if not targets & set(user_ids):
            return False
    return True
