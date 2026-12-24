import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from loguru import logger

from actions.exceptions import CopilotActionError
from clients.retry_transport import is_rate_limit_response, rate_limit_wait_seconds

POLL_INTERVAL_SECONDS = 30.0

COMPLETED_LABEL = "Task completed"
AWAITING_INPUT_LABEL = "Awaiting input"
FAILED_LABEL = "Task failed"
EXPIRED_LABEL = "Task expired"
CANCELLED_LABEL = "Task cancelled"
TIMED_OUT_LABEL = "Timed out"
ACCESS_LOST_LABEL = "Access lost"

# Task and session state -> (success, status label)
_FINAL_STATES: dict[str, tuple[bool, str]] = {
    "completed": (True, COMPLETED_LABEL),
    "waiting_for_user": (True, AWAITING_INPUT_LABEL),
    "failed": (False, FAILED_LABEL),
    "timed_out": (False, EXPIRED_LABEL),
    "cancelled": (False, CANCELLED_LABEL),
}
_ACTIVE_SESSION_STATES = ("queued", "in_progress")


@dataclass(frozen=True)
class TaskOutcome:
    """How waiting for a task ended."""

    success: bool
    status_label: str
    # The last task detail read, or None when no poll succeeded.
    task: dict[str, Any] | None

    def message(
        self,
        task_url: str,
        pull_request_url: str | None = None,
        head_branch: str | None = None,
    ) -> str:
        """The text shown on the run. Always includes ``task_url``."""
        # One line per part, so no punctuation gets glued onto a URL.
        lines: list[str] = []
        if self.status_label == COMPLETED_LABEL:
            lines.append("Copilot finished the task.")
            if pull_request_url:
                lines.append("The pull request may still be a draft.")
                lines.append(f"Pull request: {pull_request_url}")
            elif head_branch:
                lines.append(f"Any changes are on branch {head_branch}")
        elif self.status_label == AWAITING_INPUT_LABEL:
            lines.append("Copilot is waiting for input. Answer it in the task.")
        elif self.status_label == FAILED_LABEL:
            lines.append(
                self._session_error() or "The task failed and GitHub gave no reason."
            )
        elif self.status_label == EXPIRED_LABEL:
            lines.append(
                self._session_error() or "The task expired and GitHub gave no reason."
            )
        elif self.status_label == CANCELLED_LABEL:
            lines.append("The task was cancelled.")
        else:
            lines.append("The task didn't end in time. It is still running.")
            lines.append("Raise timeoutSeconds (max 6000) to wait longer.")
        lines.append(f"Task: {task_url}")
        return "\n".join(lines)

    def _session_error(self) -> str | None:
        session = latest_session(self.task) if self.task else None
        error = session.get("error") if session else None
        return error.get("message") if isinstance(error, dict) else None


def _created_at(session: dict[str, Any]) -> datetime | None:
    """Parsed, because GitHub mixes precisions, which don't sort as text."""
    try:
        created_at = datetime.fromisoformat(session["created_at"])
    except (KeyError, TypeError, ValueError):
        return None
    return created_at if created_at.tzinfo else created_at.replace(tzinfo=UTC)


def _sorted_sessions(task: dict[str, Any]) -> list[dict[str, Any]]:
    """Oldest first. Sessions without a usable date count only if none has one."""
    sessions: list[dict[str, Any]] = task.get("sessions") or []
    dated = [
        (created_at, session)
        for session in sessions
        if (created_at := _created_at(session))
    ]
    if not dated:
        return sessions
    return [session for _, session in sorted(dated, key=lambda item: item[0])]


def first_session(task: dict[str, Any]) -> dict[str, Any] | None:
    """The task's oldest session by ``created_at``: the one that started the task."""
    sessions = _sorted_sessions(task)
    return sessions[0] if sessions else None


def latest_session(task: dict[str, Any]) -> dict[str, Any] | None:
    """The task's newest session by ``created_at``."""
    sessions = _sorted_sessions(task)
    return sessions[-1] if sessions else None


def _final_result(task: dict[str, Any]) -> tuple[bool, str] | None:
    """(success, status label) when the task has ended, else None."""
    state = task.get("state")
    if state != "idle":
        return _FINAL_STATES.get(str(state))

    # A task can be idle for a moment before its session starts.
    session = latest_session(task)
    if session is None or any(
        s.get("state") in _ACTIVE_SESSION_STATES for s in task["sessions"]
    ):
        return None
    return _FINAL_STATES.get(str(session.get("state")), _FINAL_STATES["completed"])


async def wait_for_task(
    fetch: Callable[[], Awaitable[dict[str, Any] | None]],
    timeout: float,
    on_state_change: Callable[[str], Awaitable[None]],
    task_url: str,
) -> TaskOutcome:
    """
    Poll ``fetch`` (one attempt; None on a 404) until the task ends or
    ``timeout`` seconds pass. Raises ``CopilotActionError`` when the token can't
    read the task.
    """
    deadline = time.monotonic() + timeout
    task: dict[str, Any] | None = None
    state: str | None = None
    rate_limits = 0

    while True:
        is_last_poll = time.monotonic() >= deadline
        delay = POLL_INTERVAL_SECONDS
        try:
            fetched = await fetch()
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            if is_rate_limit_response(e.response):
                rate_limits += 1
                delay = rate_limit_wait_seconds(e.response.headers, rate_limits)
                logger.warning(
                    f"Rate limited while polling {task_url}, waiting {delay:.0f}s"
                )
            elif status in (401, 403):
                refused = "the token" if status == 401 else "access"
                raise CopilotActionError(
                    f"GitHub refused {refused} ({status}) while waiting. "
                    f"The task may still be running.\nTask: {task_url}",
                    status_label=ACCESS_LOST_LABEL,
                ) from e
            else:
                rate_limits = 0
                logger.warning(f"Failed to poll {task_url}, will retry: {e}")
        except (httpx.HTTPError, ValueError) as e:
            rate_limits = 0
            logger.warning(f"Failed to poll {task_url}, will retry: {e!r}")
        else:
            rate_limits = 0
            if fetched is None:
                logger.warning(f"Task not found while polling {task_url}, will retry")
            else:
                task = fetched
                if result := _final_result(task):
                    return TaskOutcome(*result, task=task)
                if task.get("state") != state:
                    state = str(task.get("state"))
                    await on_state_change(state)

        if is_last_poll:
            return TaskOutcome(False, TIMED_OUT_LABEL, task)
        await asyncio.sleep(min(delay, max(deadline - time.monotonic(), 0.0)))
