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


class ShiftScheduleUser(_ShiftScheduleModel):
    id: str | None = None


class ShiftSchedule(_ShiftScheduleModel):
    id: str
    rotations: list[ShiftScheduleRotation] | None = None
    users: list[ShiftScheduleUser] | None = None


def _has_ended(event: ShiftScheduleEvent, now: datetime) -> bool:
    if event.effective_until is None:
        return False
    ended = event.effective_until
    return (ended if ended.tzinfo else ended.replace(tzinfo=UTC)) < now


def normalize_shift_schedule(response: dict[str, Any]) -> dict[str, Any]:
    """A shift-based schedule in the shape of a classic one, or `{}` when there is none.

    The response is parsed into models here, so a shape we do not expect fails
    with a validation error. `users` (asked for with `include[]=users`) lists every
    user the schedule references, so it is the source. The members of the rotations'
    events are added to it, in case a user is missing there. The result stays a
    plain dict, with every field of the response.
    """
    body = response.get("schedule") or response
    # A schedule that was deleted answers 404, which comes back as an empty body.
    if not body.get("id"):
        return {}

    schedule = ShiftSchedule.parse_obj(body)
    users = {
        user["id"]: user
        for user in body.get("users") or []
        if isinstance(user, dict) and user.get("id")
    }

    now = datetime.now(UTC)
    for rotation in schedule.rotations or []:
        for event in rotation.events or []:
            if _has_ended(event, now):
                continue
            strategy = event.assignment_strategy
            for member in (strategy.members if strategy else None) or []:
                if member.type == "user_member" and member.user_id:
                    users.setdefault(
                        member.user_id, {"id": member.user_id, "type": "user_reference"}
                    )

    return {**body, "users": list(users.values())}
