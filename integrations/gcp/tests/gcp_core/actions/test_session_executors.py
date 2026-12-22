import json
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from gcp_core.actions.exceptions import AgentRuntimeError

ENGINE = "projects/308151239094/locations/us-east1/reasoningEngines/4908008800159531008"
SESSION = "8192837465012345678"
USER = "jason"


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


@pytest.fixture
def create_module(mock_ocean_context: None) -> Any:
    import gcp_core.actions.create_agent_session_executor

    return gcp_core.actions.create_agent_session_executor


@pytest.fixture
def delete_module(mock_ocean_context: None) -> Any:
    import gcp_core.actions.delete_agent_session_executor

    return gcp_core.actions.delete_agent_session_executor


@pytest.fixture
def port_client() -> MagicMock:
    client = MagicMock()
    client.post_run_log = AsyncMock()
    client.report_run_completed = AsyncMock()
    return client


def make_run(action: str, **execution_properties: Any) -> ActionRun:
    return ActionRun(
        id="run-123",
        status=RunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier=action),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationActionType=action,
            integrationActionExecutionProperties=execution_properties,
        ),
    )


def as_mock(outcome: Any) -> AsyncMock:
    if isinstance(outcome, Exception):
        return AsyncMock(side_effect=outcome)
    return AsyncMock(return_value=outcome)


async def run_create(
    module: Any, port_client: MagicMock, run: Any, session: Any = None
) -> AsyncMock:
    create = as_mock({"name": f"x/sessions/{SESSION}"} if session is None else session)
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch("gcp_core.actions.sessions.create_session", create),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.CreateAgentSessionExecutor().execute(run)
    return create


async def run_delete(
    module: Any, port_client: MagicMock, run: Any, outcome: Any = None
) -> AsyncMock:
    delete = as_mock(outcome)
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "delete_session", delete),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.DeleteAgentSessionExecutor().execute(run)
    return delete


async def test_a_session_is_opened_and_both_halves_of_its_address_reported(
    create_module: Any, port_client: MagicMock
) -> None:
    """A session is addressed by user and session together, so reporting only the id leaves the
    next step unable to use it."""
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER)

    create = await run_create(create_module, port_client, run)

    assert create.await_args is not None
    assert create.await_args.args[2]["userId"] == USER
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Session opened"
    assert SESSION in completed["message"]
    assert USER in completed["message"]


async def test_the_seeded_memory_reaches_the_create(
    create_module: Any, port_client: MagicMock
) -> None:
    """`state` is the session's own memory, and it goes in the body that creates the session."""
    run = make_run(
        "create_agent_session",
        agentRuntime=ENGINE,
        userId=USER,
        state={"ticket": "PORT-1"},
    )

    create = await run_create(create_module, port_client, run)

    assert create.await_args is not None
    assert create.await_args.args[2]["sessionState"] == {"ticket": "PORT-1"}


async def test_a_session_with_no_id_is_not_reported_as_opened(
    create_module: Any, port_client: MagicMock
) -> None:
    """Nothing afterwards can address a session whose id never arrived, so a run that reported
    success would hand the next step an empty input."""
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER)

    with pytest.raises(AgentRuntimeError):
        await run_create(create_module, port_client, run, session={})

    port_client.report_run_completed.assert_not_awaited()


async def test_the_opened_session_is_published_for_the_message_that_follows(
    create_module: Any, port_client: MagicMock
) -> None:
    run = WorkflowNodeRun(
        id="wf-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType="create_agent_session",
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "userId": USER,
                "ttl": "86400s",
            },
        ),
    )

    await run_create(create_module, port_client, run)

    assert run.output == {
        "agentRuntime": ENGINE,
        "sessionId": SESSION,
        "userId": USER,
    }


async def test_a_session_is_closed_with_everything_said_in_it(
    delete_module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        "delete_agent_session", agentRuntime=ENGINE, sessionId=SESSION, userId=USER
    )

    delete = await run_delete(delete_module, port_client, run)

    assert delete.await_args is not None
    assert delete.await_args.args[1] == SESSION
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Session closed"


async def test_a_refused_close_is_reported_rather_than_raised_raw(
    delete_module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        "delete_agent_session", agentRuntime=ENGINE, sessionId=SESSION, userId=USER
    )
    refusal = httpx.HTTPStatusError(
        "not found",
        request=httpx.Request("POST", "https://x"),
        response=httpx.Response(
            404,
            json={"error": {"message": "session not found"}},
            request=httpx.Request("POST", "https://x"),
        ),
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_delete(delete_module, port_client, run, outcome=refusal)

    assert "session not found" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"userId": USER}, id="no agentRuntime"),
        pytest.param({"agentRuntime": ENGINE}, id="no userId"),
        pytest.param({"agentRuntime": "not-a-name", "userId": USER}, id="not a name"),
        pytest.param(
            {
                "agentRuntime": "projects/p/locations/evil.example.com?/reasoningEngines/e",
                "userId": USER,
            },
            id="a query ends the host",
        ),
        pytest.param(
            {
                "agentRuntime": "projects/p/locations/u@evil.example.com/reasoningEngines/e",
                "userId": USER,
            },
            id="userinfo replaces the host",
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "userId": USER, "sessionId": "../sessions/x"},
            id="a session id with a path",
        ),
    ],
)
async def test_an_invalid_create_fails_before_any_call(
    create_module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    """The location is interpolated into the request host and the ids into its path, so a name
    that ends the host early would send the bearer token somewhere else."""
    run = make_run("create_agent_session", **properties)
    create = AsyncMock()

    with (
        patch.object(create_module, "ocean") as mock_ocean,
        patch("gcp_core.actions.sessions.create_session", create),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await create_module.CreateAgentSessionExecutor().execute(run)

    create.assert_not_awaited()


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"agentRuntime": ENGINE, "userId": USER}, id="no sessionId"),
        pytest.param(
            {"agentRuntime": ENGINE, "sessionId": "../sessions/x", "userId": USER},
            id="a session id with a path",
        ),
    ],
)
async def test_an_invalid_close_fails_before_any_call(
    delete_module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    """A delete naming no user cannot be addressed at all, and the API answers a wrong pair with
    an empty success, so the pair is required here."""
    run = make_run("delete_agent_session", **properties)
    delete = AsyncMock()

    with (
        patch.object(delete_module, "ocean") as mock_ocean,
        patch.object(delete_module, "delete_session", delete),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await delete_module.DeleteAgentSessionExecutor().execute(run)

    delete.assert_not_awaited()


@pytest.mark.parametrize(
    "executor,action",
    [
        pytest.param("CreateAgentSessionExecutor", "create_agent_session", id="create"),
        pytest.param("DeleteAgentSessionExecutor", "delete_agent_session", id="delete"),
    ],
)
async def test_runs_naming_one_session_are_queued_behind_each_other(
    create_module: Any, delete_module: Any, executor: str, action: str
) -> None:
    """Two creates naming one id would race, and the framework composes the queue name as
    `action:key`, so this orders runs of the same action only."""
    module = create_module if action == "create_agent_session" else delete_module
    run = make_run(action, agentRuntime=ENGINE, sessionId=SESSION, userId=USER)

    assert await getattr(module, executor)()._get_partition_key(run) == SESSION


async def test_a_create_that_names_no_session_runs_in_parallel(
    create_module: Any,
) -> None:
    """The engine names the session itself, so nothing is being contended for."""
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER)

    key = await create_module.CreateAgentSessionExecutor()._get_partition_key(run)

    assert key is None


async def test_the_session_s_own_memory_takes_values_of_any_shape(
    create_module: Any, port_client: MagicMock
) -> None:
    """The API stored a number here, so state is not held to strings."""
    run = make_run(
        "create_agent_session",
        agentRuntime=ENGINE,
        userId=USER,
        state={"n": 1, "who": "jason", "tags": ["a"]},
    )

    create = await run_create(create_module, port_client, run)

    assert create.await_args is not None
    assert create.await_args.args[2]["sessionState"] == {
        "n": 1,
        "who": "jason",
        "tags": ["a"],
    }


async def test_the_user_does_not_scope_a_close(
    delete_module: Any, port_client: MagicMock
) -> None:
    """`sessions.delete` addresses the session by name and takes no user, so closing under a user
    the session does not belong to still closes it. The run reporting it closed is truthful, and
    the input is not a safeguard."""
    run = make_run(
        "delete_agent_session",
        agentRuntime=ENGINE,
        sessionId=SESSION,
        userId="someone-else",
    )

    delete = await run_delete(delete_module, port_client, run)

    assert delete.await_args is not None
    assert delete.await_args.args[1] == SESSION
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True


async def test_a_field_the_api_refuses_creates_no_session(
    create_module: Any, port_client: MagicMock
) -> None:
    """The whole session goes in one call, so a refusal leaves nothing behind. Under the old
    two-call shape the session was created first and a refused label or ttl stranded it under an id
    a retry could not reuse."""
    run = make_run(
        "create_agent_session",
        agentRuntime=ENGINE,
        userId=USER,
        labels={"team": "Platform"},
        ttl="86400s",
    )
    refusal = httpx.HTTPStatusError(
        "bad request",
        request=httpx.Request("POST", "https://x"),
        response=httpx.Response(
            400,
            json={
                "error": {
                    "message": "Field: session.labels; Message: Label keys and values can only "
                    "contain lowercase letters, numbers, dashes and underscores."
                }
            },
            request=httpx.Request("POST", "https://x"),
        ),
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_create(create_module, port_client, run, session=refusal)

    assert "lowercase letters" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_create_that_did_not_finish_is_reported_as_unknown(
    create_module: Any, port_client: MagicMock
) -> None:
    """The create answers with an operation. If waiting for it runs out, the session may still
    appear, so the run says so rather than claiming either outcome."""
    run = make_run(
        "create_agent_session", agentRuntime=ENGINE, userId=USER, sessionId=SESSION
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_create(
            create_module, port_client, run, session=TimeoutError("waited too long")
        )

    assert "unknown" in str(error.value).lower()
    assert "retrying with the same id" in str(error.value)


async def test_everything_the_session_carries_goes_in_one_body(
    create_module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        "create_agent_session",
        agentRuntime=ENGINE,
        userId=USER,
        sessionId=SESSION,
        state={"ticket": "PORT-1"},
        displayName="Review",
        labels={"team": "platform"},
        ttl="86400s",
    )

    create = await run_create(create_module, port_client, run)

    assert create.await_args is not None
    assert create.await_args.args[1] == SESSION
    assert create.await_args.args[2] == {
        "userId": USER,
        "sessionState": {"ticket": "PORT-1"},
        "displayName": "Review",
        "labels": {"team": "platform"},
        "ttl": "86400s",
    }


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ReadTimeout("no answer"), id="the create was written"),
        pytest.param(
            TimeoutError("waited too long"), id="the operation never finished"
        ),
    ],
)
async def test_a_create_whose_outcome_cannot_be_established_says_so(
    create_module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """A timeout after the create left cannot claim nothing was created: saying so would send the
    caller to retry an id that is already taken."""
    run = make_run(
        "create_agent_session", agentRuntime=ENGINE, userId=USER, sessionId=SESSION
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_create(create_module, port_client, run, session=failure)

    assert "unknown" in str(error.value).lower()
    assert "retrying with the same id" in str(error.value)


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectError("no route"), id="no route"),
        pytest.param(httpx.ConnectTimeout("no connection"), id="connect timed out"),
        pytest.param(httpx.PoolTimeout("no slot"), id="pool exhausted"),
    ],
)
async def test_a_create_that_never_left_says_nothing_was_opened(
    create_module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """No connection was established, so unlike a read timeout this one does know."""
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER)

    with pytest.raises(AgentRuntimeError) as error:
        await run_create(create_module, port_client, run, session=failure)

    message = str(error.value)
    assert message.startswith("Could not open a session")
    assert "unknown" not in message.lower()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ReadTimeout("no answer"), id="read timed out"),
        pytest.param(httpx.ReadError("dropped"), id="read failed"),
    ],
)
async def test_a_close_whose_outcome_cannot_be_established_says_so(
    delete_module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """The request was written, so the session may be gone. Closing an already-closed session
    fails with no reason given, so a caller told it did not close would retry into that.
    """
    run = make_run(
        "delete_agent_session", agentRuntime=ENGINE, sessionId=SESSION, userId=USER
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_delete(delete_module, port_client, run, outcome=failure)

    assert "unknown" in str(error.value).lower()
    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectError("no route"), id="no route"),
        pytest.param(httpx.PoolTimeout("no slot"), id="pool exhausted"),
    ],
)
async def test_a_close_that_never_left_says_the_session_is_untouched(
    delete_module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_run(
        "delete_agent_session", agentRuntime=ENGINE, sessionId=SESSION, userId=USER
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_delete(delete_module, port_client, run, outcome=failure)

    message = str(error.value)
    assert message.startswith("Could not close session")
    assert "unknown" not in message.lower()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.WriteTimeout("stalled mid-write"), id="write timed out"),
        pytest.param(httpx.WriteError("broke mid-write"), id="write failed"),
        pytest.param(httpx.RemoteProtocolError("server hung up"), id="server hung up"),
        pytest.param(httpx.DecodingError("bad encoding"), id="body undecodable"),
        pytest.param(httpx.TooManyRedirects("looping"), id="redirected too often"),
        pytest.param(
            json.JSONDecodeError("not json", "doc", 0), id="answered with non-JSON"
        ),
    ],
)
async def test_a_create_that_may_have_left_is_never_a_definite_failure(
    create_module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """Only six of httpx's twelve transport failures prove the request never left. A write that
    broke part-way may still have created the session, and so may one whose answer could not be
    read: an undecodable or non-JSON body arrives only once the status has passed."""
    run = make_run(
        "create_agent_session", agentRuntime=ENGINE, userId=USER, sessionId=SESSION
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_create(create_module, port_client, run, session=failure)

    assert "unknown" in str(error.value).lower()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.WriteTimeout("stalled mid-write"), id="write timed out"),
        pytest.param(httpx.RemoteProtocolError("server hung up"), id="server hung up"),
        pytest.param(httpx.DecodingError("bad encoding"), id="body undecodable"),
        pytest.param(httpx.TooManyRedirects("looping"), id="redirected too often"),
        pytest.param(
            json.JSONDecodeError("not json", "doc", 0), id="answered with non-JSON"
        ),
    ],
)
async def test_a_close_that_may_have_left_is_never_a_definite_failure(
    delete_module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_run(
        "delete_agent_session", agentRuntime=ENGINE, sessionId=SESSION, userId=USER
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_delete(delete_module, port_client, run, outcome=failure)

    assert "unknown" in str(error.value).lower()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ProxyError("no proxy"), id="proxy refused"),
        pytest.param(
            httpx.UnsupportedProtocol("bad scheme"), id="unsupported protocol"
        ),
        pytest.param(httpx.LocalProtocolError("malformed"), id="malformed locally"),
    ],
)
async def test_every_never_sent_failure_says_nothing_was_created(
    create_module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """These three fail before anything is written, so unlike a write failure they do know."""
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER)

    with pytest.raises(AgentRuntimeError) as error:
        await run_create(create_module, port_client, run, session=failure)

    message = str(error.value)
    assert message.startswith("Could not open a session")
    assert "unknown" not in message.lower()


async def test_a_session_described_in_an_unreadable_shape_is_reported_not_raised(
    create_module: Any, port_client: MagicMock
) -> None:
    """The open succeeded, so the failure is about reading the answer, and it reaches Port as a
    reason rather than as a stack trace."""
    run = make_run(
        "create_agent_session", agentRuntime=ENGINE, userId=USER, sessionId=SESSION
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_create(
            create_module, port_client, run, session={"name": {"nested": "not a name"}}
        )

    assert "cannot read" in str(error.value)
