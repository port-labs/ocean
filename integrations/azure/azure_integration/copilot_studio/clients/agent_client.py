"""One message to a published Copilot Studio agent, as one user, through Microsoft's SDK."""

import re
from collections.abc import AsyncIterable
from dataclasses import dataclass, field
from http import HTTPStatus

import aiohttp
from microsoft_agents.activity import Activity
from microsoft_agents.copilotstudio.client import ConnectionSettings, CopilotClient
from port_ocean.context.ocean import ocean
from port_ocean.exceptions.identity_propagation import UserAuthRequiredError
from port_ocean.helpers.ssl import resolve_verify_param

from azure_integration.copilot_studio.actions.exceptions import (
    CopilotStudioActionError,
)

ENVIRONMENT_ID_PATTERN = re.compile(
    r"(default-)?[0-9a-f]{8}-?([0-9a-f]{4}-?){3}[0-9a-f]{12}", re.IGNORECASE
)
SIGN_IN_CARD_TYPES = frozenset(
    {
        "application/vnd.microsoft.card.oauth",
        "application/vnd.microsoft.card.signin",
    }
)
# Time allowed between two chunks of the agent's reply.
READ_TIMEOUT_SECONDS = 180
# The SDK reads the reply line by line, and one line holds a whole activity.
READ_BUFFER_BYTES = 4 * 1024 * 1024
STATUS_HINTS = {
    HTTPStatus.FORBIDDEN: "Check that the agent is shared with you",
    HTTPStatus.NOT_FOUND: "Check the environment ID and schema name, and that the agent is published",
}


@dataclass
class AgentReply:
    conversation_id: str
    texts: list[str] = field(default_factory=list)
    needs_sign_in: bool = False


async def ask_agent(
    token: str,
    environment_id: str,
    schema_name: str,
    message: str,
    conversation_id: str | None = None,
) -> AgentReply:
    """Send one message and return what the agent answered.

    Starts a new conversation when `conversation_id` is not given. A rejected token raises
    `UserAuthRequiredError`, which pauses the run for sign-in.
    """
    # The SDK builds the hostname it sends the token to from this value.
    if not ENVIRONMENT_ID_PATTERN.fullmatch(environment_id):
        raise CopilotStudioActionError(
            f"'{environment_id}' is not a Power Platform environment ID"
        )

    connector = aiohttp.TCPConnector(
        ssl=resolve_verify_param(ocean.config.ssl.third_party)
    )
    settings = ConnectionSettings(
        environment_id,
        schema_name,
        client_session_settings={
            "connector": connector,
            # The SDK opens a session per request.
            "connector_owner": False,
            # Keeps the status code, which the SDK otherwise drops.
            "raise_for_status": True,
            "trust_env": True,
            "timeout": aiohttp.ClientTimeout(
                total=None, sock_read=READ_TIMEOUT_SECONDS
            ),
            "read_bufsize": READ_BUFFER_BYTES,
        },
    )
    try:
        return await _converse(CopilotClient(settings, token), message, conversation_id)
    except aiohttp.ClientResponseError as error:
        if error.status == HTTPStatus.UNAUTHORIZED:
            raise UserAuthRequiredError(
                "Copilot Studio rejected the user's token"
            ) from error
        hint = STATUS_HINTS.get(HTTPStatus(error.status))
        raise CopilotStudioActionError(
            f"Copilot Studio returned {error.status}" + (f". {hint}" if hint else "")
        ) from error
    except (aiohttp.ClientError, TimeoutError) as error:
        raise CopilotStudioActionError(
            f"Could not reach the Copilot Studio agent: {error!r}. Check that the "
            "environment ID is the Power Platform environment ID."
        ) from error
    except ValueError as error:
        # An unreadable reply, or an endpoint the SDK refuses to send the token to.
        raise CopilotStudioActionError(
            f"Copilot Studio returned an unexpected response: {error}"
        ) from error
    finally:
        await connector.close()


async def _converse(
    client: CopilotClient, message: str, conversation_id: str | None
) -> AgentReply:
    if not conversation_id:
        conversation_id = await _start_conversation(client)

    reply = AgentReply(conversation_id=conversation_id)
    async for activity in client.ask_question(message, conversation_id):
        _collect(activity, reply)
    return reply


async def _start_conversation(client: CopilotClient) -> str:
    conversation_id = None
    greeting: AsyncIterable[Activity] = client.start_conversation()
    async for activity in greeting:
        if activity.conversation:
            conversation_id = activity.conversation.id
    # An agent without a greeting only names the conversation in a response header,
    # which the SDK keeps privately.
    conversation_id = conversation_id or client._current_conversation_id
    if not conversation_id:
        raise CopilotStudioActionError(
            "Copilot Studio did not return a conversation ID"
        )
    return conversation_id


def _collect(activity: Activity, reply: AgentReply) -> None:
    if activity.type != "message":
        return
    if activity.text:
        reply.texts.append(activity.text)
    if any(
        attachment.content_type in SIGN_IN_CARD_TYPES
        for attachment in activity.attachments or []
    ):
        reply.needs_sign_in = True
