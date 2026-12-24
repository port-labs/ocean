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

# Audit records land a little after the change they record, so the window starts
# slightly before the point it was asked to start from. Re-reading a resource
# is harmless because the upsert is idempotent.
CHANGE_FEED_OVERLAP = timedelta(minutes=2)


class PagerDutyChangeFeedTooLargeError(Exception):
    """The window is more than the change feed can cover in one read."""


def build_audit_records_params(
    resource_type: str, since: datetime, until: datetime, cursor: str | None, limit: int
) -> dict[str, Any]:
    """One page of the audit records that created or updated a `resource_type` resource."""
    params: dict[str, Any] = {
        "since": to_rfc3339(since),
        "until": to_rfc3339(until),
        "root_resource_types[]": [resource_type],
        "actions[]": ["create", "update"],
        "limit": limit,
    }
    if cursor:
        params["cursor"] = cursor
    return params


async def get_resource_ids_changed_between(
    client: "PagerDutyClient",
    resource_type: str,
    since: datetime,
    until: datetime,
    page_size: int,
) -> list[str]:
    """Ids of the `resource_type` resources the audit trail shows created or updated in the window.

    Raises `PagerDutyChangeFeedTooLargeError` when the window is longer than the audit
    trail can be read in one request.
    """
    if until - since > MAX_AUDIT_RECORDS_WINDOW:
        raise PagerDutyChangeFeedTooLargeError(
            f"The audit trail can be read {MAX_AUDIT_RECORDS_WINDOW.days} days at a time, "
            f"asked for {since} to {until}"
        )

    resource_ids: dict[str, None] = {}
    cursor: str | None = None
    while True:
        data = await client.send_api_request(
            endpoint=AUDIT_RECORDS_ENDPOINT,
            query_params=build_audit_records_params(
                resource_type, since, until, cursor, page_size
            ),
        )
        for record in data.get("records", []):
            if resource_id := (record.get("root_resource") or {}).get("id"):
                resource_ids[resource_id] = None
        if not (cursor := data.get("next_cursor")):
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
