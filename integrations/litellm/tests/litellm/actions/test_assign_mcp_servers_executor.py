from unittest.mock import MagicMock

import httpx
import pytest
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from litellm.actions.assign_mcp_servers_executor import AssignMcpServersExecutor
from litellm.helpers.exceptions import LitellmActionError, MissingScopeError
from tests.litellm.actions.conftest import make_action_run, make_run


def _agent(*servers: str) -> dict[str, object]:
    return {
        "agent_id": "agent-1",
        "object_permission": {"mcp_servers": list(servers), "models": ["gpt-4o"]},
    }


@pytest.fixture
def executor() -> AssignMcpServersExecutor:
    return AssignMcpServersExecutor()


async def test_adds_new_servers_and_keeps_existing_ones(
    executor: AssignMcpServersExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.side_effect = [
        _agent("jira"),
        _agent("jira", "srv-slack"),
    ]
    run = make_run(
        "assign_mcp_servers",
        {"agentId": "agent-1", "mcpServers": ["srv-jira", "Slack"]},
    )

    await executor.execute(run)

    read, patch = client.send_api_request.await_args_list
    assert read.args == ("v1/agents/agent-1",)
    # "jira" is the alias of srv-jira, so only Slack is new. The stored alias
    # stays as it was.
    assert patch.args == ("v1/agents/agent-1",)
    assert patch.kwargs == {
        "method": "PATCH",
        "json_data": {"object_permission": {"mcp_servers": ["jira", "srv-slack"]}},
    }
    registered = ocean_mocks.register_raw.await_args.args[1][0]
    assert registered["object_permission"]["mcp_servers"] == ["srv-jira", "srv-slack"]
    assert run.output == {
        "agentId": "agent-1",
        "added": ["srv-slack"],
        "alreadyAssigned": ["srv-jira"],
        "mcpServers": ["srv-jira", "srv-slack"],
    }
    port_client.report_run_completed.assert_awaited_once_with(
        run,
        True,
        "Assigned MCP servers srv-slack to LiteLLM agent agent-1.",
        status_label="Servers assigned",
    )


async def test_already_assigned_servers_change_nothing(
    executor: AssignMcpServersExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _agent("srv-jira")
    run = make_run("assign_mcp_servers", {"agentId": "agent-1", "mcpServers": ["jira"]})

    await executor.execute(run)

    assert client.send_api_request.await_count == 1
    assert run.output == {
        "agentId": "agent-1",
        "added": [],
        "alreadyAssigned": ["srv-jira"],
        "mcpServers": ["srv-jira"],
    }
    assert port_client.report_run_completed.await_args.kwargs == {
        "status_label": "Already assigned"
    }


async def test_agent_without_permissions_gets_the_servers(
    executor: AssignMcpServersExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [
        {"agent_id": "agent-1", "object_permission": None},
        _agent("srv-jira"),
    ]

    await executor.execute(
        make_run("assign_mcp_servers", {"agentId": "agent-1", "mcpServers": ["jira"]})
    )

    patch = client.send_api_request.await_args_list[1]
    assert patch.kwargs["json_data"] == {
        "object_permission": {"mcp_servers": ["srv-jira"]}
    }


async def test_unknown_server_fails_before_reading_the_agent(
    executor: AssignMcpServersExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    with pytest.raises(LitellmActionError, match="do not exist in LiteLLM: github"):
        await executor.execute(
            make_run(
                "assign_mcp_servers",
                {"agentId": "agent-1", "mcpServers": ["jira", "github"]},
            )
        )

    client.send_api_request.assert_not_awaited()


async def test_unknown_agent_reports_the_proxy_reason(
    executor: AssignMcpServersExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    request = httpx.Request("GET", "http://litellm.test/v1/agents/nope")
    response = httpx.Response(
        404, json={"detail": "Agent with ID nope not found"}, request=request
    )
    client.send_api_request.side_effect = httpx.HTTPStatusError(
        "404", request=request, response=response
    )

    with pytest.raises(LitellmActionError) as error:
        await executor.execute(
            make_run("assign_mcp_servers", {"agentId": "nope", "mcpServers": ["jira"]})
        )

    assert str(error.value) == (
        "Could not read LiteLLM agent nope: HTTP 404: Agent with ID nope not found"
    )


async def test_unexpected_server_list_is_left_alone(
    executor: AssignMcpServersExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = {
        "agent_id": "agent-1",
        "object_permission": {"mcp_servers": "jira"},
    }

    with pytest.raises(LitellmActionError, match="unexpected shape"):
        await executor.execute(
            make_run(
                "assign_mcp_servers", {"agentId": "agent-1", "mcpServers": ["jira"]}
            )
        )

    assert client.send_api_request.await_count == 1


@pytest.mark.parametrize(
    "properties",
    [
        {"mcpServers": ["jira"]},
        {"agentId": "agent-1"},
        {"agentId": "a", "mcpServers": []},
    ],
)
async def test_missing_input_is_rejected(
    executor: AssignMcpServersExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    properties: dict[str, object],
) -> None:
    with pytest.raises(InvalidActionParametersError):
        await executor.execute(make_run("assign_mcp_servers", properties))

    client.send_list_request.assert_not_awaited()


async def test_partition_key_is_the_agent(executor: AssignMcpServersExecutor) -> None:
    run = make_run("assign_mcp_servers", {"agentId": "agent-1"})
    assert await executor._get_partition_key(run) == "agent-1"
    assert await executor._get_partition_key(make_run("assign_mcp_servers", {})) is None


async def test_blank_server_reference_is_rejected(
    executor: AssignMcpServersExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    with pytest.raises(InvalidActionParametersError, match="mcpServers"):
        await executor.execute(
            make_run("assign_mcp_servers", {"agentId": "agent-1", "mcpServers": [" "]})
        )

    client.send_list_request.assert_not_awaited()


async def test_forbidden_patch_reports_the_missing_permission(
    executor: AssignMcpServersExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [
        {"agent_id": "agent-1", "object_permission": None},
        MissingScopeError("v1/agents/agent-1"),
    ]

    with pytest.raises(LitellmActionError) as error:
        await executor.execute(
            make_run(
                "assign_mcp_servers", {"agentId": "agent-1", "mcpServers": ["jira"]}
            )
        )

    assert str(error.value).startswith(
        "Could not update the MCP servers of LiteLLM agent agent-1: Permission denied"
    )
    assert error.value.status_label == "Assign failed"


async def test_entities_from_workflow_inputs_are_accepted(
    executor: AssignMcpServersExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent("srv-slack")]

    await executor.execute(
        make_run(
            "assign_mcp_servers",
            {
                "agentId": {"identifier": "agent-1", "title": "Helpdesk"},
                "mcpServers": [{"identifier": "srv-slack", "title": "Slack"}],
            },
        )
    )

    read, update = client.send_api_request.await_args_list
    assert read.args == ("v1/agents/agent-1",)
    assert update.kwargs["json_data"] == {
        "object_permission": {"mcp_servers": ["srv-slack"]}
    }


async def test_self_service_run_completes_without_workflow_output(
    executor: AssignMcpServersExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent("srv-jira")]

    await executor.execute(
        make_action_run(
            "assign_mcp_servers", {"agentId": "agent-1", "mcpServers": ["jira"]}
        )
    )

    assert port_client.report_run_completed.await_args.kwargs == {
        "status_label": "Servers assigned"
    }


async def test_partition_key_reads_an_agent_entity(
    executor: AssignMcpServersExecutor,
) -> None:
    # A workflow entity input sends the whole entity, and runs on that agent
    # must still be serialized.
    run = make_run(
        "assign_mcp_servers",
        {"agentId": {"identifier": " agent-1 ", "title": "Helpdesk"}},
    )
    assert await executor._get_partition_key(run) == "agent-1"
    blank = make_run("assign_mcp_servers", {"agentId": {"identifier": " "}})
    assert await executor._get_partition_key(blank) is None
