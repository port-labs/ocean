"""Which PagerDuty resources changed since a point in time.

The list endpoints of schedules, services and escalation policies cannot be
filtered by update time, so changes are read from the account's audit trail
instead: every create or update of one of them is one record. The ids found
there are then fetched one by one, because a resource fetched by id ignores the
list filters.
"""

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from port_ocean.utils.relative_time import to_rfc3339
from pydantic.v1 import BaseModel, ValidationError

if TYPE_CHECKING:
    from clients.pagerduty import PagerDutyClient

AUDIT_RECORDS_ENDPOINT = "audit/records"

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

# The window starts slightly before the cursor, so a record stamped right at
# the boundary is not missed. Re-reading a resource is harmless because the
# upsert is idempotent.
CHANGE_FEED_OVERLAP = timedelta(minutes=2)


class PagerDutyChangeFeedError(Exception):
    """The change feed could not be read, so what changed is unknown."""


class PagerDutyChangeFeedTooLargeError(PagerDutyChangeFeedError):
    """The window is more than the change feed can cover in one read."""


class PagerDutyChangeFeedUnavailableError(PagerDutyChangeFeedError):
    """The change feed answered with something other than a page of records."""


class AuditRootResource(BaseModel):
    id: str | None = None


class AuditRecord(BaseModel):
    root_resource: AuditRootResource | None = None


class AuditRecordsPage(BaseModel):
    # Required, so an empty body (which is what a 404 comes back as) is rejected
    # instead of being read as "nothing changed".
    records: list[AuditRecord]
    next_cursor: str | None = None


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
