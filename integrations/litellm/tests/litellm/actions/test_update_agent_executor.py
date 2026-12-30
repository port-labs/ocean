from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from litellm.actions.update_agent_executor import UpdateAgentExecutor
from litellm.helpers.exceptions import LitellmActionError, MissingScopeError
from tests.litellm.actions.conftest import make_action_run, make_run

CARD = {
    "name": "helpdesk",
    "url": "http://agents.internal/helpdesk/",
    "description": "Answers IT questions",
    "version": "1.0.0",
    "skills": [{"id": "chat", "name": "Chat"}],
}


def _agent(*servers: str, **fields: Any) -> dict[str, Any]:
    return {
        "agent_id": "agent-1",
        "agent_name": "helpdesk",
        "agent_card_params": dict(CARD),
        "litellm_params": {"model": "gpt-4o", "make_public": False},
        "object_permission": {"mcp_servers": list(servers)},
        **fields,
    }


@pytest.fixture
def executor() -> UpdateAgentExecutor:
    return UpdateAgentExecutor()


async def test_description_change_keeps_the_rest_of_the_card(
    executor: UpdateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent()]
    run = make_run(
        "update_agent", {"agentId": "agent-1", "description": " Triages tickets "}
    )

    await executor.execute(run)

    read, patch = client.send_api_request.await_args_list
    assert read.args == ("v1/agents/agent-1",)
    assert patch.args == ("v1/agents/agent-1",)
    assert patch.kwargs == {
        "method": "PATCH",
        "json_data": {"agent_card_params": {**CARD, "description": "Triages tickets"}},
    }
    # No MCP servers were requested or stored, so none are listed.
    client.send_list_request.assert_not_awaited()
    assert run.output == {
        "agentId": "agent-1",
        "agentName": "helpdesk",
        "mcpServers": [],
        "updated": ["description"],
    }
    port_client.report_run_completed.assert_awaited_once_with(
        run,
        True,
        "Updated the description of LiteLLM agent agent-1.",
        status_label="Agent updated",
    )


async def test_mcp_servers_replace_the_current_list(
    executor: UpdateAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.side_effect = [
        _agent("jira"),
        _agent("srv-slack"),
    ]
    run = make_run("update_agent", {"agentId": "agent-1", "mcpServers": ["Slack"]})

    await executor.execute(run)

    patch = client.send_api_request.await_args_list[1]
    assert patch.kwargs["json_data"] == {
        "object_permission": {"mcp_servers": ["srv-slack"]}
    }
    registered = ocean_mocks.register_raw.await_args.args[1][0]
    assert registered["object_permission"]["mcp_servers"] == ["srv-slack"]
    assert run.output["mcpServers"] == ["srv-slack"]
    assert run.output["updated"] == ["MCP servers"]


async def test_rename_sets_the_agent_and_card_name(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent(agent_name="triage")]
    run = make_run("update_agent", {"agentId": "agent-1", "name": "triage"})

    await executor.execute(run)

    body = client.send_api_request.await_args_list[1].kwargs["json_data"]
    assert body == {
        "agent_name": "triage",
        "agent_card_params": {**CARD, "name": "triage"},
    }
    assert run.output["agentName"] == "triage"


async def test_config_merges_params_and_inputs_win(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent()]
    run = make_run(
        "update_agent",
        {
            "agentId": "agent-1",
            "url": "http://agents.internal/v2/",
            "config": {
                "enabled": False,
                "rpm_limit": 30,
                "litellm_params": {"model": "gpt-5"},
                "agent_card_params": {"version": "2.0.0", "url": "http://ignored/"},
            },
        },
    )

    await executor.execute(run)

    body = client.send_api_request.await_args_list[1].kwargs["json_data"]
    assert body == {
        "enabled": False,
        "rpm_limit": 30,
        "litellm_params": {"model": "gpt-5", "make_public": False},
        "agent_card_params": {
            **CARD,
            "version": "2.0.0",
            "url": "http://agents.internal/v2/",
        },
    }
    assert run.output["updated"] == [
        "enabled",
        "rpm_limit",
        "litellm_params",
        "url",
        "agent_card_params",
    ]
    assert ocean_mocks.port_client.report_run_completed.await_args.args[2] == (
        "Updated the enabled, rpm_limit, litellm_params, url and "
        "agent_card_params of LiteLLM agent agent-1."
    )


async def test_nothing_to_update_fails_without_patching(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _agent()

    with pytest.raises(LitellmActionError, match="Nothing to update") as error:
        await executor.execute(
            make_run(
                "update_agent",
                {
                    "agentId": "agent-1",
                    "name": " ",
                    "description": "",
                    "mcpServers": [],
                    "config": None,
                },
            )
        )

    assert error.value.status_label == "Invalid inputs"
    # Decided from the inputs alone, before any call to LiteLLM.
    client.send_api_request.assert_not_awaited()


async def test_config_cannot_set_access_fields(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    with pytest.raises(
        InvalidActionParametersError, match="config cannot set object_permission"
    ):
        await executor.execute(
            make_run(
                "update_agent",
                {"agentId": "agent-1", "config": {"object_permission": {}}},
            )
        )

    client.send_api_request.assert_not_awaited()


async def test_unknown_mcp_server_fails_before_the_agent_changes(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    with pytest.raises(LitellmActionError, match="do not exist in LiteLLM: github"):
        await executor.execute(
            make_run("update_agent", {"agentId": "agent-1", "mcpServers": ["github"]})
        )

    client.send_api_request.assert_not_awaited()


async def test_unknown_agent_reports_the_proxy_reason(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    request = httpx.Request("GET", "http://proxy/v1/agents/nope")
    client.send_api_request.side_effect = httpx.HTTPStatusError(
        "404",
        request=request,
        response=httpx.Response(
            404,
            request=request,
            json={"detail": "Agent with ID nope not found"},
        ),
    )

    with pytest.raises(LitellmActionError) as error:
        await executor.execute(
            make_run("update_agent", {"agentId": "nope", "description": "x"})
        )

    assert str(error.value).startswith("Could not read LiteLLM agent nope")
    assert error.value.status_label == "Update failed"


async def test_forbidden_patch_reports_the_missing_permission(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [
        _agent(),
        MissingScopeError("v1/agents/agent-1"),
    ]

    with pytest.raises(LitellmActionError) as error:
        await executor.execute(
            make_run("update_agent", {"agentId": "agent-1", "description": "x"})
        )

    assert str(error.value).startswith(
        "Could not update LiteLLM agent agent-1: Permission denied"
    )
    assert error.value.status_label == "Update failed"


async def test_stored_servers_are_resolved_for_the_catalog(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    # The run changed only the description, but the agent has servers stored
    # by alias, so the catalog still needs them resolved to server ids.
    client.send_api_request.side_effect = [_agent("jira"), _agent("jira")]

    await executor.execute(
        make_run("update_agent", {"agentId": "agent-1", "description": "x"})
    )

    client.send_list_request.assert_awaited_once()
    registered = ocean_mocks.register_raw.await_args.args[1][0]
    assert registered["object_permission"]["mcp_servers"] == ["srv-jira"]


async def test_unreadable_servers_leave_the_catalog_to_the_resync(
    executor: UpdateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.side_effect = [_agent("jira"), _agent("jira")]
    client.send_list_request.side_effect = MissingScopeError("v1/mcp/server")
    run = make_run("update_agent", {"agentId": "agent-1", "description": "x"})

    await executor.execute(run)

    ocean_mocks.register_raw.assert_not_awaited()
    warning = port_client.post_run_log.await_args_list[-1]
    assert "until the next resync" in warning.args[1]
    assert port_client.report_run_completed.await_args.args[1] is True


async def test_entities_from_workflow_inputs_are_accepted(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent("srv-slack")]

    await executor.execute(
        make_run(
            "update_agent",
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
    executor: UpdateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent()]

    await executor.execute(
        make_action_run("update_agent", {"agentId": "agent-1", "description": "x"})
    )

    completed = port_client.report_run_completed.await_args
    assert completed.args[1] is True
    assert completed.args[2] == "Updated the description of LiteLLM agent agent-1."
    assert completed.kwargs == {"status_label": "Agent updated"}


@pytest.mark.parametrize(
    "properties",
    [{}, {"agentId": " "}, {"agentId": "agent-1", "mcpServers": [" "]}],
)
async def test_invalid_inputs_are_rejected(
    executor: UpdateAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    properties: dict[str, Any],
) -> None:
    with pytest.raises(InvalidActionParametersError):
        await executor.execute(make_run("update_agent", properties))

    client.send_api_request.assert_not_awaited()


async def test_partition_key_reads_an_agent_entity(
    executor: UpdateAgentExecutor,
) -> None:
    run = make_run(
        "update_agent", {"agentId": {"identifier": " agent-1 ", "title": "Helpdesk"}}
    )
    assert await executor._get_partition_key(run) == "agent-1"
    blank = make_run("update_agent", {"agentId": {"identifier": " "}})
    assert await executor._get_partition_key(blank) is None


async def test_mcp_servers_are_listed_once(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent("srv-jira")]

    await executor.execute(
        make_run("update_agent", {"agentId": "agent-1", "mcpServers": ["jira"]})
    )

    # The list that checks the input also names the servers for the catalog.
    client.send_list_request.assert_awaited_once()


async def test_agent_disabled_by_the_update_is_removed_from_port(
    executor: UpdateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = [_agent(), _agent(enabled=False)]

    await executor.execute(
        make_run("update_agent", {"agentId": "agent-1", "config": {"enabled": False}})
    )

    ocean_mocks.unregister_raw.assert_awaited_once()
    ocean_mocks.register_raw.assert_not_awaited()


@pytest.mark.parametrize("field", ["enabled", "execution_mode"])
async def test_config_null_that_would_change_the_agent_is_rejected(
    executor: UpdateAgentExecutor, client: MagicMock, field: str
) -> None:
    with pytest.raises(InvalidActionParametersError, match=field):
        await executor.execute(
            make_run("update_agent", {"agentId": "agent-1", "config": {field: None}})
        )

    client.send_api_request.assert_not_awaited()
