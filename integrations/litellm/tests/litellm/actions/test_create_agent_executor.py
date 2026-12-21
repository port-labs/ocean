from unittest.mock import MagicMock, patch

import httpx
import pytest
from port_ocean.context.event import EventType, event, event_context
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from litellm.config.port_app_config import LitellmPortAppConfig
from litellm.actions.create_agent_executor import CreateAgentExecutor
from litellm.helpers.exceptions import LitellmActionError, LitellmConfigError
from tests.litellm.actions.conftest import agent_mapping, make_action_run, make_run

CREATED = {
    "agent_id": "agent-1",
    "agent_name": "helpdesk",
    "object_permission": {"mcp_servers": ["srv-jira"]},
    "static_headers": {"Authorization": "secret"},
}


@pytest.fixture
def executor() -> CreateAgentExecutor:
    return CreateAgentExecutor()


async def test_creates_agent_registers_it_and_completes(
    executor: CreateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = CREATED
    run = make_run(
        "create_agent",
        {
            "name": "helpdesk",
            "url": "http://agents.test/helpdesk",
            "description": "IT helpdesk",
            "mcpServers": ["jira", "srv-jira"],
            "config": {"litellm_params": {"model": "gpt-4o"}},
        },
    )

    await executor.execute(run)

    client.send_api_request.assert_awaited_once_with(
        "v1/agents",
        method="POST",
        json_data={
            "agent_name": "helpdesk",
            "litellm_params": {"model": "gpt-4o"},
            "agent_card_params": {
                "name": "helpdesk",
                "url": "http://agents.test/helpdesk",
                "description": "IT helpdesk",
            },
            "object_permission": {"mcp_servers": ["srv-jira"]},
        },
    )
    registered = ocean_mocks.register_raw.await_args.args[1][0]
    assert registered["agent_id"] == "agent-1"
    # The lookup that checked mcpServers also resolves the catalog relations.
    client.send_list_request.assert_awaited_once_with("v1/mcp/server")
    assert "static_headers" not in registered
    assert run.output == {"agentId": "agent-1", "agentName": "helpdesk"}
    port_client.report_run_completed.assert_awaited_once_with(
        run,
        True,
        "Created LiteLLM agent 'helpdesk' with id agent-1",
        status_label="Agent created",
    )


async def test_without_mcp_servers_skips_the_server_lookup(
    executor: CreateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = {
        "agent_id": "agent-1",
        "agent_name": "helpdesk",
    }
    run = make_action_run("create_agent", {"name": "helpdesk"})

    await executor.execute(run)

    client.send_list_request.assert_not_awaited()
    body = client.send_api_request.await_args.kwargs["json_data"]
    assert body == {"agent_name": "helpdesk", "agent_card_params": {"name": "helpdesk"}}
    port_client.report_run_completed.assert_awaited_once()


async def test_unknown_mcp_server_fails_before_creating(
    executor: CreateAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    run = make_run(
        "create_agent",
        {"name": "helpdesk", "mcpServers": ["x"]},
    )

    with pytest.raises(LitellmActionError, match="do not exist in LiteLLM: x"):
        await executor.execute(run)

    client.send_api_request.assert_not_awaited()


async def test_missing_name_is_rejected(
    executor: CreateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    with pytest.raises(InvalidActionParametersError, match="name"):
        await executor.execute(make_run("create_agent", {"url": "http://a.test"}))

    client.send_api_request.assert_not_awaited()


async def test_proxy_rejection_is_reported_with_its_reason(
    executor: CreateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    request = httpx.Request("POST", "http://litellm.test/v1/agents")
    response = httpx.Response(
        400,
        json={"detail": "Agent with name helpdesk already exists"},
        request=request,
    )
    client.send_api_request.side_effect = httpx.HTTPStatusError(
        "400", request=request, response=response
    )

    with pytest.raises(LitellmActionError) as error:
        await executor.execute(make_run("create_agent", {"name": "helpdesk"}))

    assert str(error.value) == (
        "Could not create LiteLLM agent 'helpdesk': HTTP 400: "
        "Agent with name helpdesk already exists"
    )
    assert error.value.status_label == "Creation failed"
    port_client.report_run_completed.assert_not_awaited()


async def test_response_without_agent_id_fails(
    executor: CreateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = {"agent_name": "helpdesk"}

    with pytest.raises(LitellmActionError, match="did not return an agent_id"):
        await executor.execute(make_run("create_agent", {"name": "helpdesk"}))

    ocean_mocks.register_raw.assert_not_awaited()


async def test_catalog_failure_does_not_fail_the_run(
    executor: CreateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = CREATED
    ocean_mocks.register_raw.side_effect = httpx.ConnectError("port down")

    await executor.execute(make_run("create_agent", {"name": "helpdesk"}))

    warning = port_client.post_run_log.await_args_list[-1]
    assert "until the next resync" in warning.args[1]
    assert port_client.report_run_completed.await_args.args[1] is True


async def test_empty_optional_inputs_sent_as_null_are_accepted(
    executor: CreateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = CREATED
    run = make_run(
        "create_agent",
        {
            "name": "  helpdesk  ",
            "url": " ",
            "description": None,
            "mcpServers": None,
            "config": None,
        },
    )

    await executor.execute(run)

    body = client.send_api_request.await_args.kwargs["json_data"]
    assert body == {"agent_name": "helpdesk", "agent_card_params": {"name": "helpdesk"}}
    port_client.report_run_completed.assert_awaited_once()


@pytest.mark.parametrize(
    ("config", "field"),
    [
        ({"litellm_params": ["gpt-4o"]}, "config.litellm_params"),
        ({"agent_card_params": "card"}, "config.agent_card_params"),
    ],
)
async def test_config_object_fields_must_be_objects(
    executor: CreateAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    config: dict[str, object],
    field: str,
) -> None:
    run = make_run("create_agent", {"name": "helpdesk", "config": config})

    with pytest.raises(
        InvalidActionParametersError,
        match=f"{field}: Input should be a valid dictionary",
    ):
        await executor.execute(run)

    client.send_api_request.assert_not_awaited()


async def test_blank_name_is_rejected(
    executor: CreateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    with pytest.raises(InvalidActionParametersError, match="name"):
        await executor.execute(make_run("create_agent", {"name": "   "}))

    client.send_api_request.assert_not_awaited()


async def test_validation_errors_do_not_echo_submitted_values(
    executor: CreateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    request = httpx.Request("POST", "http://litellm.test/v1/agents")
    response = httpx.Response(
        422,
        json={
            "detail": [
                {
                    "type": "int_parsing",
                    "loc": ["body", "tpm_limit"],
                    "msg": "Input should be a valid integer",
                    "input": "Bearer secret-value",
                }
            ]
        },
        request=request,
    )
    client.send_api_request.side_effect = httpx.HTTPStatusError(
        "422", request=request, response=response
    )

    with pytest.raises(LitellmActionError) as error:
        await executor.execute(make_run("create_agent", {"name": "helpdesk"}))

    assert str(error.value) == (
        "Could not create LiteLLM agent 'helpdesk': HTTP 422: "
        "tpm_limit: Input should be a valid integer"
    )


async def test_timeout_warns_the_agent_may_exist(
    executor: CreateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = httpx.ReadTimeout("slow")

    with pytest.raises(LitellmActionError, match="may still have been carried out"):
        await executor.execute(make_run("create_agent", {"name": "helpdesk"}))


async def test_missing_integration_config_is_an_action_error(
    executor: CreateAgentExecutor, ocean_mocks: MagicMock
) -> None:
    with patch(
        "litellm.actions.abstract_executor.create_litellm_client",
        side_effect=LitellmConfigError("litellmAccessToken is required."),
    ):
        with pytest.raises(LitellmActionError, match="litellmAccessToken is required"):
            await executor.execute(make_run("create_agent", {"name": "helpdesk"}))


@pytest.mark.parametrize("include_disabled", [False, True])
async def test_disabled_agent_is_removed_from_port_unless_the_mapping_syncs_it(
    executor: CreateAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    include_disabled: bool,
) -> None:
    client.send_api_request.return_value = {**CREATED, "enabled": False}
    handler = ocean_mocks.integration.port_app_config_handler
    handler.get_port_app_config.return_value = agent_mapping(include_disabled)

    await executor.execute(
        make_run("create_agent", {"name": "helpdesk", "config": {"enabled": False}})
    )

    assert ocean_mocks.register_raw.await_count == (1 if include_disabled else 0)
    # The resync would delete it, so the action deletes it now instead of
    # leaving it shown as enabled until then.
    assert ocean_mocks.unregister_raw.await_count == (0 if include_disabled else 1)


@pytest.mark.parametrize(
    "field",
    [
        "object_permission",
        "access_group_ids",
        "static_headers",
        "extra_headers",
        "identity",
        "kill_switch",
        "agent_name",
    ],
)
async def test_config_cannot_grant_access_or_set_credentials(
    executor: CreateAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    field: str,
) -> None:
    run = make_run("create_agent", {"name": "helpdesk", "config": {field: {}}})

    with pytest.raises(
        InvalidActionParametersError, match=f"config cannot set {field}"
    ):
        await executor.execute(run)

    client.send_api_request.assert_not_awaited()


async def test_config_card_is_kept_and_named_inputs_win(
    executor: CreateAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = CREATED

    await executor.execute(
        make_run(
            "create_agent",
            {
                "name": "helpdesk",
                "url": "http://agents.test/helpdesk",
                "config": {
                    "agent_card_params": {"version": "2", "name": "old", "url": "x"}
                },
            },
        )
    )

    body = client.send_api_request.await_args.kwargs["json_data"]
    assert body["agent_card_params"] == {
        "version": "2",
        "name": "helpdesk",
        "url": "http://agents.test/helpdesk",
    }


async def test_catalog_update_works_inside_a_real_action_run_event(
    executor: CreateAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    # The fixture replaces event_context; this test uses Ocean's own, which
    # copies the mapping from the action-run event into the nested event.
    config = agent_mapping(include_disabled=True)

    async def load_mapping() -> LitellmPortAppConfig:
        # As the real handler does, loading the mapping sets it on the event.
        event.port_app_config = config
        return config

    ocean_mocks.integration.port_app_config_handler.get_port_app_config.side_effect = (
        load_mapping
    )
    client.send_api_request.return_value = CREATED

    with patch("litellm.actions.abstract_executor.event_context", event_context):
        async with event_context(EventType.ACTION_RUN):
            await executor.execute(make_run("create_agent", {"name": "helpdesk"}))

    ocean_mocks.register_raw.assert_awaited_once()
    assert port_client.report_run_completed.await_args.args[1] is True
    assert not any(
        "until the next resync" in call.args[1]
        for call in port_client.post_run_log.await_args_list
    )
