from typing import Any

from loguru import logger
from pydantic import ValidationError

from gcp_core.actions.agent_runtime import create_session
from gcp_core.actions.exceptions import (
    TRANSPORT_FAILURES,
    AgentRuntimeError,
    request_failed,
)
from gcp_core.actions.models import AgentSession


async def open_session(
    name: str,
    session_id: str | None,
    body: dict[str, Any],
    token: str,
    unknown: str,
) -> str:
    """`unknown` is the caller's, because what an uncertain create leaves unsettled differs by
    who chose the id: one the caller named can be collided with on a retry."""
    try:
        session = await create_session(name, session_id, body, token)
    except TRANSPORT_FAILURES as error:
        raise request_failed(
            error, f"open a session on agent runtime '{name}'", unknown
        ) from error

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
