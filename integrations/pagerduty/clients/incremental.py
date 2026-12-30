"""Which PagerDuty incidents changed since a point in time.

The incident list endpoint can only be filtered by creation time, so changes
are read from the account's log entries instead: every state change of an
incident (triggered, acknowledged, resolved, reassigned, edited) is one entry.
The ids found there are then fetched one by one and checked against the
selector, because an incident fetched by id ignores the list filters.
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

# With no `since`, `until` or `date_range=all`, the incident list only covers
# the last month, so an older incident must not be sent by an incremental run.
DEFAULT_INCIDENT_WINDOW_MONTHS = 1

# Log entries land a little after the change they record, so the window starts
# slightly before the point it was asked to start from. Re-reading an incident
# is harmless because the upsert is idempotent.
CHANGE_FEED_OVERLAP = timedelta(minutes=2)


class PagerDutyChangeFeedTooLargeError(Exception):
    """The window holds more log entries than offset pagination can reach."""


class PagerDutyChangeFeedUnavailableError(Exception):
    """The change feed answered with something other than a page of entries."""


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
