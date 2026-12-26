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


def refused(status_code: int, body: Any, prefix: str) -> AgentRuntimeError:
    """What `agent_runtime` raises once it has turned a refusal into this action's own error."""
    response = httpx.Response(
        status_code, json=body, request=httpx.Request("POST", "https://x")
    )
    return AgentRuntimeError.from_response(response, prefix)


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


async def run_delete(
    module: Any, port_client: MagicMock, run: Any, outcome: Any = None
) -> AsyncMock:
    delete = as_mock(outcome)
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch("gcp_core.actions.abstract_executor.ocean", mock_ocean),
        patch.object(module, "delete_session", delete),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.DeleteAgentSessionExecutor().execute(run)
    return delete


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
    assert completed["message"].startswith(f"Closed session {SESSION} on {ENGINE}")


async def test_a_refused_close_is_reported_rather_than_raised_raw(
    delete_module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        "delete_agent_session", agentRuntime=ENGINE, sessionId=SESSION, userId=USER
    )
    refusal = refused(
        404,
        {"error": {"message": "session not found"}},
        f"Could not close session {SESSION} on agent runtime '{ENGINE}'",
    )

    with pytest.raises(AgentRuntimeError) as error:
        await run_delete(delete_module, port_client, run, outcome=refusal)

    assert "session not found" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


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
        patch("gcp_core.actions.abstract_executor.ocean", mock_ocean),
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


async def test_closes_of_one_session_are_queued_behind_each_other(
    delete_module: Any,
) -> None:
    run = make_run("delete_agent_session", agentRuntime=ENGINE, sessionId=SESSION)

    key = await delete_module.DeleteAgentSessionExecutor()._get_partition_key(run)

    assert key == SESSION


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


async def test_a_closed_session_is_published_for_a_later_step(
    delete_module: Any, port_client: MagicMock
) -> None:
    """The other four actions publish what they acted on, and a step after a close has no other
    way to name the session that is now gone."""
    run = WorkflowNodeRun(
        id="wf-close-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType="delete_agent_session",
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "sessionId": SESSION,
                "userId": USER,
            },
        ),
    )

    await run_delete(delete_module, port_client, run)

    assert run.output == {"agentRuntime": ENGINE, "sessionId": SESSION}
