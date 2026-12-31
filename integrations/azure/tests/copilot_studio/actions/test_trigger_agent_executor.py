import json
from collections.abc import AsyncIterator, Generator
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from port_ocean.core.models import (
    ActionRun,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)
from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from port_ocean.exceptions.identity_propagation import UserAuthRequiredError
from yarl import URL

from azure_integration.copilot_studio.helpers.exceptions import (
    CopilotStudioActionError,
)
from azure_integration.copilot_studio.actions.trigger_agent_executor import (
    TriggerCopilotAgentExecutor,
)

_ENV_ID = "Default-11111111-2222-3333-4444-5555555555ab"
_HOST = "default111111112222333344445555555555.ab.environment.api.powerplatform.com"
_DISCOVERY = "/copilotstudio/agents/cr1_agent/conversation-endpoints"
_CREATE = "/copilotstudio/dataverse-backed/authenticated/bots/cr1_agent/conversations"
_TURN = f"{_CREATE}/conv-1"
_ENDPOINTS = {
    "createConversation": f"https://{_HOST}{_CREATE}",
    "executeTurn": f"https://{_HOST}{_CREATE}/{{conversationId}}",
    "continueTurn": f"https://{_HOST}{_CREATE}/{{conversationId}}/continue",
}
_MODULE = "azure_integration.copilot_studio.actions.trigger_agent_executor"
_CLIENT = "azure_integration.copilot_studio.clients.agent_conversation"
_PROPERTIES = {
    "environmentId": _ENV_ID,
    "agentSchemaName": "cr1_agent",
    "message": "hello",
}


def _run(properties: dict[str, Any] | None = None) -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id="run-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="azure",
            integrationProvider="azure",
            integrationInvocationType="trigger_copilot_agent",
            integrationActionExecutionProperties=(
                _PROPERTIES if properties is None else properties
            ),
        ),
    )


def _events(*activities: dict[str, Any]) -> bytes:
    return "".join(
        f"event: activity\ndata: {json.dumps(activity)}\n\n" for activity in activities
    ).encode()


def _message(text: str, **extra: Any) -> dict[str, Any]:
    return {
        "type": "message",
        "text": text,
        "conversation": {"id": "conv-1"},
        **extra,
    }


@dataclass
class _Sent:
    url: URL
    authorization: str
    body: Any


@dataclass
class _Vendor:
    """Copilot Studio on a local server, so the SDK and aiohttp run for real."""

    responses: dict[str, web.Response] = field(default_factory=dict)
    requests: list[_Sent] = field(default_factory=list)

    def add(
        self,
        path: str,
        *,
        status: int = 200,
        payload: Any = None,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> None:
        if payload is not None:
            body = json.dumps(payload).encode()
            headers = {"Content-Type": "application/json", **(headers or {})}
        self.responses[path] = web.Response(status=status, body=body, headers=headers)


@pytest.fixture(autouse=True)
async def vendor() -> AsyncIterator[_Vendor]:
    fake = _Vendor()

    async def answer(request: web.Request) -> web.Response:
        return fake.responses.get(request.path, web.Response(status=599))

    app = web.Application()
    app.router.add_route("*", "/{path:.*}", answer)
    server = TestServer(app)
    await server.start_server()
    send = aiohttp.ClientSession._request

    async def to_local_server(
        session: aiohttp.ClientSession, method: str, url: Any, **kwargs: Any
    ) -> aiohttp.ClientResponse:
        original = URL(url)
        fake.requests.append(
            _Sent(original, kwargs["headers"]["Authorization"], kwargs.get("json"))
        )
        return await send(session, method, server.make_url(original.path), **kwargs)

    with (
        patch.object(aiohttp.ClientSession, "_request", to_local_server),
        patch(f"{_CLIENT}.ocean") as mock_ocean,
        patch(f"{_CLIENT}.resolve_verify_param", return_value=True),
    ):
        mock_ocean.config.ssl.third_party = None
        yield fake
    await server.close()


@pytest.fixture
def port_client() -> Generator[MagicMock, None, None]:
    with patch(f"{_MODULE}.ocean") as mock_ocean:
        mock_ocean.port_client.post_run_log = AsyncMock()
        mock_ocean.port_client.report_run_completed = AsyncMock()
        yield mock_ocean.port_client


@pytest.fixture
def as_user() -> Generator[AsyncMock, None, None]:
    with patch(
        f"{_MODULE}.resolve_user_token", AsyncMock(return_value="user-token")
    ) as mock:
        yield mock


def _mock_conversation(vendor: _Vendor, *replies: dict[str, Any]) -> None:
    vendor.add(_DISCOVERY, payload=_ENDPOINTS)
    vendor.add(
        _CREATE,
        body=_events(_message("greeting")),
        headers={"x-ms-conversationid": "conv-1"},
    )
    vendor.add(_TURN, body=_events(*replies))


async def test_runs_as_the_user_and_reports_the_reply(
    vendor: _Vendor, port_client: MagicMock, as_user: AsyncMock
) -> None:
    _mock_conversation(
        vendor, {"type": "typing"}, _message("first"), _message("second")
    )
    run = _run()

    await TriggerCopilotAgentExecutor().execute(run)

    assert [r.url.path for r in vendor.requests] == [_DISCOVERY, _CREATE, _TURN]
    assert {r.url.host for r in vendor.requests} == {_HOST}
    assert {r.authorization for r in vendor.requests} == {"Bearer user-token"}
    activity = vendor.requests[2].body["activity"]
    assert activity["text"] == "hello"
    assert activity["conversation"]["id"] == "conv-1"
    port_client.report_run_completed.assert_awaited_once_with(
        run, success=True, message="first\n\nsecond"
    )
    assert run.output == {"reply": "first\n\nsecond", "conversationId": "conv-1"}


async def test_agent_without_a_greeting(
    vendor: _Vendor, port_client: MagicMock, as_user: AsyncMock
) -> None:
    _mock_conversation(vendor, _message("answer"))
    vendor.add(_CREATE, headers={"x-ms-conversationid": "conv-1"})
    run = _run()

    await TriggerCopilotAgentExecutor().execute(run)

    assert run.output == {"reply": "answer", "conversationId": "conv-1"}


async def test_large_activity(
    vendor: _Vendor, port_client: MagicMock, as_user: AsyncMock
) -> None:
    _mock_conversation(vendor, _message("x" * 500_000))
    run = _run()

    await TriggerCopilotAgentExecutor().execute(run)

    assert run.output is not None
    assert len(run.output["reply"]) == 500_000


async def test_continues_an_existing_conversation(
    vendor: _Vendor, port_client: MagicMock, as_user: AsyncMock
) -> None:
    _mock_conversation(vendor, _message("again"))

    await TriggerCopilotAgentExecutor().execute(
        _run({**_PROPERTIES, "conversationId": "conv-1"})
    )

    assert [r.url.path for r in vendor.requests] == [_DISCOVERY, _TURN]


@pytest.mark.parametrize("missing", ["environmentId", "agentSchemaName", "message"])
async def test_missing_input(missing: str) -> None:
    properties = {k: v for k, v in _PROPERTIES.items() if k != missing}

    with pytest.raises(InvalidActionParametersError, match=missing):
        await TriggerCopilotAgentExecutor().execute(_run(properties))


async def test_fails_without_a_user_token(
    vendor: _Vendor, port_client: MagicMock
) -> None:
    with patch(f"{_MODULE}.resolve_user_token", AsyncMock(return_value=None)):
        with pytest.raises(CopilotStudioActionError, match="identity propagation"):
            await TriggerCopilotAgentExecutor().execute(_run())

    assert not vendor.requests


async def test_action_run_is_refused(vendor: _Vendor, port_client: MagicMock) -> None:
    run = MagicMock(spec=ActionRun)
    run.execution_properties = _PROPERTIES

    with patch(f"{_MODULE}.resolve_user_token", AsyncMock(return_value=None)):
        with pytest.raises(CopilotStudioActionError, match="workflow node"):
            await TriggerCopilotAgentExecutor().execute(run)

    assert not vendor.requests


async def test_sign_in_needed_sends_nothing(
    vendor: _Vendor, port_client: MagicMock
) -> None:
    with patch(
        f"{_MODULE}.resolve_user_token",
        AsyncMock(side_effect=UserAuthRequiredError()),
    ):
        with pytest.raises(UserAuthRequiredError):
            await TriggerCopilotAgentExecutor().execute(_run())

    assert not vendor.requests


@pytest.mark.parametrize("rejected", [_DISCOVERY, _CREATE, _TURN])
async def test_rejected_token_asks_for_sign_in(
    vendor: _Vendor, port_client: MagicMock, as_user: AsyncMock, rejected: str
) -> None:
    _mock_conversation(vendor, _message("answer"))
    vendor.add(rejected, status=401)

    with pytest.raises(UserAuthRequiredError):
        await TriggerCopilotAgentExecutor().execute(_run())

    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "status,expected",
    [(403, "shared with you"), (404, "published"), (500, "500"), (520, "520")],
)
async def test_vendor_error(
    vendor: _Vendor,
    port_client: MagicMock,
    as_user: AsyncMock,
    status: int,
    expected: str,
) -> None:
    _mock_conversation(vendor, _message("answer"))
    vendor.add(_TURN, status=status)

    with pytest.raises(CopilotStudioActionError, match=expected):
        await TriggerCopilotAgentExecutor().execute(_run())

    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://evil.example.com/conversations",
        "http://x.ab.environment.api.powerplatform.com/conversations",
        "https://x.environment.api.powerplatform.com@evil.example.com/conversations",
        None,
    ],
)
async def test_token_is_not_sent_to_an_unexpected_endpoint(
    vendor: _Vendor,
    port_client: MagicMock,
    as_user: AsyncMock,
    endpoint: str | None,
) -> None:
    vendor.add(_DISCOVERY, payload={**_ENDPOINTS, "createConversation": endpoint})

    with pytest.raises(CopilotStudioActionError, match="unexpected"):
        await TriggerCopilotAgentExecutor().execute(_run())

    assert len(vendor.requests) == 1


async def test_bad_environment_id_sends_nothing(
    vendor: _Vendor, port_client: MagicMock, as_user: AsyncMock
) -> None:
    with pytest.raises(InvalidActionParametersError, match="environment ID"):
        await TriggerCopilotAgentExecutor().execute(
            _run({**_PROPERTIES, "environmentId": "evil.example.com/"})
        )

    assert not vendor.requests


async def test_unreachable_agent(port_client: MagicMock, as_user: AsyncMock) -> None:
    with patch.object(
        aiohttp.ClientSession,
        "_request",
        AsyncMock(side_effect=aiohttp.ClientConnectionError("no such host")),
    ):
        with pytest.raises(CopilotStudioActionError, match="Could not reach"):
            await TriggerCopilotAgentExecutor().execute(_run())


@pytest.mark.parametrize(
    "reply,expected",
    [
        (
            _message(
                "Sign in",
                attachments=[{"contentType": "application/vnd.microsoft.card.oauth"}],
            ),
            "sign in to one of its connections",
        ),
        (_message("", attachments=[]), "did not answer with text"),
    ],
)
async def test_reply_that_needs_a_chat_fails_the_run(
    vendor: _Vendor,
    port_client: MagicMock,
    as_user: AsyncMock,
    reply: dict[str, Any],
    expected: str,
) -> None:
    _mock_conversation(vendor, reply)

    with pytest.raises(CopilotStudioActionError, match=expected):
        await TriggerCopilotAgentExecutor().execute(_run())

    port_client.report_run_completed.assert_not_awaited()


async def test_partition_key() -> None:
    executor = TriggerCopilotAgentExecutor()

    assert await executor._get_partition_key(_run()) is None
    assert (
        await executor._get_partition_key(
            _run({**_PROPERTIES, "conversationId": "conv-1"})
        )
        == "conv-1"
    )
