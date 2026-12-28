"""The Agent Tasks API's two objects, shared by the resync and the actions."""

from datetime import UTC, datetime
from typing import Any

from loguru import logger
from pydantic import BaseModel, ConfigDict


class _AgentModel(BaseModel):
    """
    Declares only the fields the code reads. The API is in public preview, so
    everything else is kept as it was sent, for mappings to use.
    """

    model_config = ConfigDict(extra="allow", frozen=True)

    id: str
    state: str | None = None

    def to_raw(self, exclude: set[str] | None = None) -> dict[str, Any]:
        """The object as GitHub sent it. Fields it left out stay out."""
        return self.model_dump(exclude_unset=True, exclude=exclude)


def _parse_time(value: str | None) -> datetime | None:
    """Parsed, because GitHub mixes precisions, which don't sort as text."""
    if not value:
        return None
    try:
        # fromisoformat drops digits past microseconds, which the API sends.
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class AgentSession(_AgentModel):
    """One session of a task. Only the task detail call returns sessions."""

    model: str | None = None
    created_at: str | None = None
    completed_at: str | None = None
    user: dict[str, Any] | None = None
    error: dict[str, Any] | None = None

    @property
    def duration_seconds(self) -> float | None:
        """``completed_at - created_at``, or None while the session is open."""
        if not self.created_at or not self.completed_at:
            return None
        created = _parse_time(self.created_at)
        completed = _parse_time(self.completed_at)
        if created is None or completed is None:
            logger.warning(
                f"Could not parse timestamps of Copilot agent session {self.id}"
            )
            return None
        return round((completed - created).total_seconds(), 3)

    @property
    def error_message(self) -> str | None:
        return self.error.get("message") if self.error else None


def _created_at(session: AgentSession) -> datetime:
    return _parse_time(session.created_at) or datetime.min.replace(tzinfo=UTC)


class AgentTask(_AgentModel):
    """A Copilot cloud agent task, as listed, started or read in detail."""

    html_url: str | None = None
    creator: dict[str, Any] | None = None
    artifacts: list[dict[str, Any]] | None = None
    sessions: list[AgentSession] | None = None

    @property
    def head_branch(self) -> str | None:
        return self._branch("head_ref")

    @property
    def base_branch(self) -> str | None:
        return self._branch("base_ref")

    @property
    def pull_request_id(self) -> int | None:
        return self._artifact_data("pull").get("id")

    @property
    def first_session(self) -> AgentSession | None:
        """The oldest session: the one that started the task."""
        return min(self.sessions or [], key=_created_at, default=None)

    @property
    def latest_session(self) -> AgentSession | None:
        return max(self.sessions or [], key=_created_at, default=None)

    def _artifact_data(self, kind: str) -> dict[str, Any]:
        for artifact in self.artifacts or []:
            if artifact.get("type") == kind:
                return artifact.get("data") or {}
        return {}

    def _branch(self, key: str) -> str | None:
        ref = self._artifact_data("branch").get(key)
        return ref.removeprefix("refs/heads/") if ref else None
