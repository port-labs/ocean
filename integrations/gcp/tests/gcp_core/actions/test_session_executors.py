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
    module: Any,
    port_client: MagicMock,
    run: Any,
    session: Any = None,
    patched: Any = None,
) -> tuple[AsyncMock, AsyncMock]:
    create = as_mock({"id": SESSION} if session is None else session)
    patch_call = as_mock(
        {"name": f"…/sessions/{SESSION}"} if patched is None else patched
    )
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "create_session", create),
        patch.object(module, "patch_session", patch_call),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.CreateAgentSessionExecutor().execute(run)
    return create, patch_call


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

    create, _ = await run_create(create_module, port_client, run)

    assert create.await_args is not None
    assert create.await_args.args[2] == USER
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Session opened"
    assert SESSION in completed["message"]
    assert USER in completed["message"]


async def test_the_metadata_is_set_in_one_patch_or_none(
    create_module: Any, port_client: MagicMock
) -> None:
    """A patch that leaves labels out of its mask empties them, so everything the caller supplied
    goes in one patch and there is never a second."""
    run = make_run(
        "create_agent_session",
        agentRuntime=ENGINE,
        userId=USER,
        displayName="Review",
        labels={"team": "platform"},
        ttl="86400s",
    )

    _, patch_call = await run_create(create_module, port_client, run)

    assert patch_call.await_count == 1
    assert patch_call.await_args is not None
    assert patch_call.await_args.args[2] == {
        "displayName": "Review",
        "labels": {"team": "platform"},
        "ttl": "86400s",
    }


async def test_no_metadata_means_no_patch_at_all(
    create_module: Any, port_client: MagicMock
) -> None:
    """The create answers with a finished session, so a caller asking for nothing extra pays for
    no second call."""
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER)

    _, patch_call = await run_create(create_module, port_client, run)

    patch_call.assert_not_awaited()


async def test_the_seeded_memory_reaches_the_create(
    create_module: Any, port_client: MagicMock
) -> None:
    """`state` is the session's own memory, and it survives every later patch, so it is seeded at
    creation rather than set afterwards."""
    run = make_run(
        "create_agent_session",
        agentRuntime=ENGINE,
        userId=USER,
        state={"ticket": "PORT-1"},
    )

    create, _ = await run_create(create_module, port_client, run)

    assert create.await_args is not None
    assert create.await_args.args[4] == {"ticket": "PORT-1"}


async def test_a_session_with_no_id_is_not_reported_as_opened(
    create_module: Any, port_client: MagicMock
) -> None:
    """Nothing afterwards can address a session whose id never arrived, so a run that reported
    success would hand the next step an empty input."""
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER)

    with pytest.raises(create_module.AgentRuntimeError):
        await run_create(create_module, port_client, run, session={})

    port_client.report_run_completed.assert_not_awaited()


async def test_a_session_that_opened_but_could_not_be_set_up_says_both(
    create_module: Any, port_client: MagicMock
) -> None:
    """The session exists by then, so the failure has to name it or it is left behind unnamed, at
    an id a retry of a named create can no longer use.

    The documented refusals -- a `ttl` under the minimum, a label the API cannot store -- are
    refused before the create now, so what is left here is a refusal nothing documents.
    """
    run = make_run(
        "create_agent_session", agentRuntime=ENGINE, userId=USER, displayName="Review"
    )
    refusal = httpx.HTTPStatusError(
        "bad request",
        request=httpx.Request("PATCH", "https://x"),
        response=httpx.Response(
            400,
            json={"error": {"message": "displayName is too long"}},
            request=httpx.Request("PATCH", "https://x"),
        ),
    )

    with pytest.raises(create_module.AgentRuntimeError) as error:
        await run_create(create_module, port_client, run, patched=refusal)

    assert SESSION in str(error.value)
    assert "displayName is too long" in str(error.value)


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

    await run_create(
        create_module,
        port_client,
        run,
        patched={"expireTime": "2026-12-20T10:00:00Z"},
    )

    assert run.output == {
        "agentRuntime": ENGINE,
        "sessionId": SESSION,
        "userId": USER,
        "expireTime": "2026-12-20T10:00:00Z",
    }


async def test_a_session_is_closed_with_everything_said_in_it(
    delete_module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        "delete_agent_session", agentRuntime=ENGINE, sessionId=SESSION, userId=USER
    )

    delete = await run_delete(delete_module, port_client, run)

    assert delete.await_args is not None
    assert delete.await_args.args[2:4] == (SESSION, USER)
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

    with pytest.raises(delete_module.AgentRuntimeError) as error:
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
            {"agentRuntime": ENGINE, "userId": USER, "sessionId": "../sessions/x"},
            id="a session id with a path",
        ),
    ],
)
async def test_an_invalid_create_fails_before_any_call(
    create_module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    run = make_run("create_agent_session", **properties)
    create = AsyncMock()

    with (
        patch.object(create_module, "ocean") as mock_ocean,
        patch.object(create_module, "create_session", create),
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
        pytest.param({"agentRuntime": ENGINE, "sessionId": SESSION}, id="no userId"),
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


@pytest.mark.parametrize(
    "labels",
    [
        pytest.param({"count": 5}, id="a number"),
        pytest.param({"team": None}, id="a null"),
        pytest.param({"nested": {"a": "b"}}, id="an object"),
    ],
)
async def test_a_label_the_api_cannot_store_fails_before_the_session_exists(
    create_module: Any, port_client: MagicMock, labels: dict[str, Any]
) -> None:
    """The API refuses a non-string label value, but only on the patch, which runs after the
    session is open. Refusing the input instead leaves nothing behind to clean up."""
    run = make_run(
        "create_agent_session", agentRuntime=ENGINE, userId=USER, labels=labels
    )
    create = AsyncMock()

    with (
        patch.object(create_module, "ocean") as mock_ocean,
        patch.object(create_module, "create_session", create),
        patch.object(create_module, "patch_session", AsyncMock()),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await create_module.CreateAgentSessionExecutor().execute(run)

    create.assert_not_awaited()


async def test_the_session_s_own_memory_takes_values_of_any_shape(
    create_module: Any, port_client: MagicMock
) -> None:
    """Unlike labels: the API stored a number here, so state is not held to strings."""
    run = make_run(
        "create_agent_session",
        agentRuntime=ENGINE,
        userId=USER,
        state={"n": 1, "who": "jason", "tags": ["a"]},
    )

    create, _ = await run_create(create_module, port_client, run)

    assert create.await_args is not None
    assert create.await_args.args[4] == {"n": 1, "who": "jason", "tags": ["a"]}


async def test_an_id_the_engine_chose_that_cannot_be_addressed_is_reported(
    create_module: Any, port_client: MagicMock
) -> None:
    """Every other call is given an id an input model already checked. This one is given the
    engine's own, so the guard beside the interpolation can actually fire here, and its refusal
    has to read as a reason rather than as a crash."""
    run = make_run(
        "create_agent_session", agentRuntime=ENGINE, userId=USER, ttl="86400s"
    )

    with (
        patch.object(create_module, "ocean") as mock_ocean,
        patch.object(
            create_module,
            "create_session",
            AsyncMock(return_value={"id": "../../sessions/other"}),
        ),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(create_module.AgentRuntimeError):
            await create_module.CreateAgentSessionExecutor().execute(run)


@pytest.mark.parametrize(
    "ttl",
    [
        pytest.param("60s", id="under the documented minimum"),
        pytest.param("86399s", id="one second under"),
        pytest.param("24h", id="not a duration"),
        pytest.param("86400", id="no trailing s"),
        pytest.param("-86400s", id="negative"),
        # Only the format check reaches these: the number in each is at or above the minimum, so
        # the floor alone would let them through.
        pytest.param("86400x", id="a long enough number, wrong unit"),
        pytest.param("86400 seconds", id="a long enough number, spelled out"),
        pytest.param("ttls", id="not a number at all"),
        # Each of these passed the first version of this check and would have reached the patch.
        pytest.param("\u0668\u0666\u0664\u0660\u0660s", id="arabic-indic digits"),
        pytest.param("86400s\n", id="a trailing newline"),
        pytest.param(
            "86400.1234567890s", id="more fractional digits than a duration carries"
        ),
        pytest.param("999999999999999s", id="longer than a duration carries"),
    ],
)
async def test_a_ttl_the_api_will_refuse_fails_before_the_session_exists(
    create_module: Any, port_client: MagicMock, ttl: str
) -> None:
    """`ttl` is documented Input only with a minimum of 24 hours. Left to the API, that refusal
    arrives on the patch, which runs after the session is open: the run fails, the session stays,
    and a retry of the same named create is refused because the id is taken."""
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER, ttl=ttl)
    create = AsyncMock()

    with (
        patch.object(create_module, "ocean") as mock_ocean,
        patch.object(create_module, "create_session", create),
        patch.object(create_module, "patch_session", AsyncMock()),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await create_module.CreateAgentSessionExecutor().execute(run)

    create.assert_not_awaited()


@pytest.mark.parametrize("ttl", ["86400s", "86400.5s", "604800s"])
async def test_a_ttl_the_api_accepts_reaches_the_patch(
    create_module: Any, port_client: MagicMock, ttl: str
) -> None:
    run = make_run("create_agent_session", agentRuntime=ENGINE, userId=USER, ttl=ttl)

    _, patch_call = await run_create(create_module, port_client, run)

    assert patch_call.await_args is not None
    assert patch_call.await_args.args[2] == {"ttl": ttl}


async def test_the_user_does_not_scope_a_close(
    delete_module: Any, port_client: MagicMock
) -> None:
    """The agent's delete method takes a user id but does not scope the deletion by it: closing
    under a user the session does not belong to still closes it. So the run reporting the
    conversation closed is truthful, and the input is not a safeguard. Pinned because the read
    method behaves the opposite way, answering an empty success for a user it does not match.
    """
    run = make_run(
        "delete_agent_session",
        agentRuntime=ENGINE,
        sessionId=SESSION,
        userId="someone-else",
    )

    delete = await run_delete(delete_module, port_client, run)

    assert delete.await_args is not None
    assert delete.await_args.args[2:4] == (SESSION, "someone-else")
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True


async def test_the_longest_duration_the_format_carries_is_accepted(
    create_module: Any, port_client: MagicMock
) -> None:
    """The ceiling is the format's own, so the value on it is valid rather than refused."""
    from gcp_core.actions.models import MAX_SESSION_TTL_SECONDS

    run = make_run(
        "create_agent_session",
        agentRuntime=ENGINE,
        userId=USER,
        ttl=f"{MAX_SESSION_TTL_SECONDS}s",
    )

    _, patch_call = await run_create(create_module, port_client, run)

    assert patch_call.await_args is not None
    assert patch_call.await_args.args[2] == {"ttl": f"{MAX_SESSION_TTL_SECONDS}s"}
