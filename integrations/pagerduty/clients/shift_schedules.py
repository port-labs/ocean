"""Shift-based (v3) schedules, which the classic `/schedules` API can neither list nor fetch."""

from datetime import UTC, datetime
from typing import Any

from port_ocean.utils.time import convert_str_to_utc_datetime

SHIFT_SCHEDULES_ENDPOINT = "v3/schedules"
SHIFT_SCHEDULES_KEY = "schedules"
SHIFT_SCHEDULES_AUDIT_TYPE = "schedules_v3"


def normalize_shift_schedule(response: dict[str, Any]) -> dict[str, Any]:
    """A shift-based schedule in the shape of a classic one, or `{}` when there is none.

    The members live in the rotations' events, so they are flattened into `users`,
    which is what the default mapping and the email lookup read.
    """
    schedule = response.get("schedule") or response
    if not schedule.get("id"):
        return {}

    now = datetime.now(UTC)
    user_ids: dict[str, None] = {}
    for rotation in schedule.get("rotations") or []:
        for event in rotation.get("events") or []:
            ended = event.get("effective_until")
            if ended and convert_str_to_utc_datetime(ended) < now:
                continue
            members = (event.get("assignment_strategy") or {}).get("members") or []
            for member in members:
                if member.get("type") == "user_member" and member.get("user_id"):
                    user_ids[member["user_id"]] = None

    return {
        **schedule,
        "users": [{"id": user_id, "type": "user_reference"} for user_id in user_ids],
    }
