"""Shift-based (v3) schedules, which the classic `/schedules` API can neither list nor fetch."""

from datetime import UTC, datetime
from typing import Any

from pydantic.v1 import BaseModel, Extra

SHIFT_SCHEDULES_ENDPOINT = "v3/schedules"
SHIFT_SCHEDULES_KEY = "schedules"
SHIFT_SCHEDULES_AUDIT_TYPE = "schedules_v3"


class _ShiftScheduleModel(BaseModel):
    class Config:
        extra = Extra.allow


class ShiftScheduleMember(_ShiftScheduleModel):
    type: str | None = None
    user_id: str | None = None


class ShiftScheduleAssignmentStrategy(_ShiftScheduleModel):
    members: list[ShiftScheduleMember] | None = None


class ShiftScheduleEvent(_ShiftScheduleModel):
    effective_until: datetime | None = None
    assignment_strategy: ShiftScheduleAssignmentStrategy | None = None


class ShiftScheduleRotation(_ShiftScheduleModel):
    events: list[ShiftScheduleEvent] | None = None


class ShiftSchedule(_ShiftScheduleModel):
    id: str
    rotations: list[ShiftScheduleRotation] | None = None


def _has_ended(event: ShiftScheduleEvent, now: datetime) -> bool:
    if event.effective_until is None:
        return False
    ended = event.effective_until
    return (ended if ended.tzinfo else ended.replace(tzinfo=UTC)) < now


def normalize_shift_schedule(response: dict[str, Any]) -> dict[str, Any]:
    """A shift-based schedule in the shape of a classic one, or `{}` when there is none.

    The response is parsed into models here, so a shape we do not expect fails
    with a validation error. The members live in the rotations' events, so they
    are flattened into `users`, which is what the default mapping and the email
    lookup read. The result stays a plain dict, with every field of the response.
    """
    body = response.get("schedule") or response
    # A schedule that was deleted answers 404, which comes back as an empty body.
    if not body.get("id"):
        return {}

    schedule = ShiftSchedule.parse_obj(body)
    now = datetime.now(UTC)
    user_ids: dict[str, None] = {}
    for rotation in schedule.rotations or []:
        for event in rotation.events or []:
            if _has_ended(event, now):
                continue
            strategy = event.assignment_strategy
            for member in (strategy.members if strategy else None) or []:
                if member.type == "user_member" and member.user_id:
                    user_ids[member.user_id] = None

    return {
        **body,
        "users": [{"id": user_id, "type": "user_reference"} for user_id in user_ids],
    }
