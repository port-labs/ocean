from typing import Any

from loguru import logger
from pydantic import ValidationError

from gcp_core.actions.agent_runtime import create_session, read_session_events
from gcp_core.actions.exceptions import (
    TRANSPORT_FAILURES,
    AgentRuntimeError,
    request_failed,
)
from gcp_core.actions.models import AgentSession, SessionEvent
from gcp_core.actions.utils import MAX_AGENT_TEXT_CHARS, attempt


async def open_session(
    name: str,
    session_id: str | None,
    body: dict[str, Any],
    token: str,
) -> str:
    session = await attempt(
        create_session(name, session_id, body, token),
        f"open a session on agent runtime '{name}'",
    )

    if session is None:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' finished opening a session without describing it, so "
            f"whether one exists is unknown"
        )

    try:
        opened = AgentSession.model_validate(session).session_id
    except ValidationError as error:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' opened a session and described it in a shape this action "
            f"cannot read: {error}"
        ) from error
    if not opened:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' opened a session but named no id for it"
        )

    logger.info(f"Opened session {opened} on agent runtime {name}")
    return opened


def _turn(event: dict[str, Any]) -> dict[str, Any]:
    """One turn, out of the event that carries it.

    The schema requires `author` and `timestamp` of every event. The text is optional and arrives
    split across parts; `errorMessage` is where a turn that failed says why.
    """
    turn = SessionEvent.model_validate(event)
    said = turn.said()
    error = turn.errorMessage
    if error:
        said = f"{said} [{error}]" if said else f"[{error}]"
    return {
        "author": turn.author,
        "timestamp": turn.timestamp,
        "text": said[:MAX_AGENT_TEXT_CHARS],
    }


def transcript(turns: list[dict[str, Any]]) -> str:
    """The conversation as a person reads it."""
    lines = [f"{turn['author']}: {turn['text']}" for turn in turns if turn["text"]]
    return "\n".join(lines)[:MAX_AGENT_TEXT_CHARS]


async def read_conversation(
    name: str,
    session_id: str,
    wanted: int,
    token: str,
) -> tuple[list[dict[str, Any]], bool]:
    """The last `wanted` turns of a session, oldest first, and whether that is all of them.

    The listing answers oldest-first, so asking for a cap of it would answer with the opening of a
    long conversation rather than what was just said.
    """
    try:
        events, complete = await read_session_events(
            name, session_id, wanted, "timestamp desc", token
        )
    except TimeoutError as error:
        raise AgentRuntimeError(
            f"Reading session {session_id} on agent runtime '{name}' outlasted its bound, so the "
            f"conversation was not read. Ask for fewer turns: {error}"
        ) from error
    except TRANSPORT_FAILURES as error:
        raise request_failed(
            error, f"read session {session_id} on agent runtime '{name}'"
        ) from error

    try:
        turns = [_turn(event) for event in events]
    except ValidationError as error:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' answered session {session_id} with a turn this action "
            f"cannot read: {error}"
        ) from error

    if not turns and not complete:
        # Nothing was read at all, so calling the conversation empty would be a false claim.
        raise AgentRuntimeError(
            f"The conversation in session {session_id} on agent runtime '{name}' could not be "
            "read: the listing offered another page but returned no turns."
        )

    # Read newest-first so a cap keeps the latest turns, then put them back in the order they
    # were said.
    turns.reverse()

    logger.info(
        f"Read {len(turns)} turns from session {session_id} on agent runtime {name}"
    )
    return turns, complete
