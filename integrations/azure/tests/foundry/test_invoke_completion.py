from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.core.models import (
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)

from azure_integration.foundry.helpers.invoke_completion import (
    complete_invoke_run_for_response,
    complete_invoke_run_from_webhook,
    sync_invoke_catalog_for_run,
)
from azure_integration.foundry.kinds import ObjectKind


def _run(run_id: str) -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id=run_id,
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="azure-ai-foundry",
            integrationProvider="azure-ai-foundry",
            integrationInvocationType="invoke_agent",
            integrationActionExecutionProperties={
                "projectEndpoint": "https://x/api/projects/p",
            },
        ),
    )


def _ocean() -> MagicMock:
    mock = MagicMock()
    mock.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock.port_client.report_run_completed = AsyncMock()
    mock.port_client.post_run_log = AsyncMock()
    return mock


@asynccontextmanager
async def _mock_foundry_client_for_run(
    _run: WorkflowNodeRun,
) -> AsyncIterator[MagicMock]:
    yield MagicMock()


@pytest.mark.asyncio
async def test_complete_treats_409_as_already_done() -> None:
    run = _run("run_1")
    mock_ocean = _ocean()
    with (
        patch("azure_integration.foundry.helpers.invoke_completion.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.stream_manager.get_stream_manager"
        ) as mock_manager,
    ):
        mock_manager.return_value.untrack_for_run = AsyncMock()
        assert (
            await complete_invoke_run_for_response(
                run,
                response_id="resp_1",
                response_body={"id": "resp_1", "status": "completed"},
                success=True,
                source="test",
            )
            is True
        )
    assert (
        mock_ocean.port_client.report_run_completed.await_args.kwargs["should_raise"]
        is False
    )

    mock_ocean = _ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock(
        side_effect=RuntimeError("port down")
    )
    with (
        patch("azure_integration.foundry.helpers.invoke_completion.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.stream_manager.get_stream_manager"
        ) as mock_manager,
        pytest.raises(RuntimeError, match="port down"),
    ):
        mock_manager.return_value.untrack_for_run = AsyncMock()
        await complete_invoke_run_for_response(
            _run("run_fail"),
            response_id="resp_fail",
            response_body={"id": "resp_fail"},
            success=True,
            source="test",
        )


@pytest.mark.asyncio
async def test_webhook_answer_and_arm_id_endpoint() -> None:
    run = _run("run_wh")
    assert run.config is not None
    run.config.integrationActionExecutionProperties.update(
        {"agentId": "agent-1", "reportInvocationStatus": True}
    )
    run.output = {"responseId": "resp_wh", "conversationId": "conv_1"}
    mock_ocean = _ocean()
    get_resource = AsyncMock(
        return_value={
            "id": "resp_wh",
            "status": "completed",
            "usage": {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
        }
    )
    with (
        patch("azure_integration.foundry.helpers.invoke_completion.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.asyncio.sleep",
            AsyncMock(),
        ),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.ResponsesExporter"
        ) as exporter_cls,
        patch(
            "azure_integration.foundry.helpers.invoke_completion.foundry_client_for_run",
            _mock_foundry_client_for_run,
        ),
        patch(
            "azure_integration.foundry.stream_manager.get_stream_manager"
        ) as mock_manager,
        patch(
            "azure_integration.foundry.helpers.invoke_completion.sync_invoke_catalog_for_run",
            AsyncMock(),
        ),
    ):
        exporter_cls.return_value.get_resource = get_resource
        mock_manager.return_value.untrack_for_run = AsyncMock()
        assert await complete_invoke_run_from_webhook(
            run, event_type="response.completed", response_id="resp_wh"
        )
    assert run.output["inputTokens"] == 1
    assert run.output["outputTokens"] == 2
    assert run.output["totalTokens"] == 3

    run_jq = _run("run_jq")
    arm_id = (
        "/subscriptions/s/resourceGroups/rg/providers/"
        "Microsoft.CognitiveServices/accounts/acct/projects/p"
    )
    assert run_jq.config is not None
    run_jq.config.integrationActionExecutionProperties = {
        "projectArmId": "{{ .outputs.fetch_agent.projectId }}",
    }
    run_jq.output = {"responseId": "resp_jq", "projectArmId": arm_id}
    mock_ocean = _ocean()
    get_resource = AsyncMock(
        return_value={"id": "resp_jq", "status": "completed", "usage": {}}
    )
    with (
        patch("azure_integration.foundry.helpers.invoke_completion.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.asyncio.sleep",
            AsyncMock(),
        ),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.ResponsesExporter"
        ) as exporter_cls,
        patch(
            "azure_integration.foundry.helpers.invoke_completion.foundry_client_for_run",
            _mock_foundry_client_for_run,
        ),
        patch(
            "azure_integration.foundry.stream_manager.get_stream_manager"
        ) as mock_manager,
        patch(
            "azure_integration.foundry.helpers.invoke_completion.sync_invoke_catalog_for_run",
            AsyncMock(),
        ),
    ):
        exporter_cls.return_value.get_resource = get_resource
        mock_manager.return_value.untrack_for_run = AsyncMock()
        await complete_invoke_run_from_webhook(
            run_jq, event_type="response.completed", response_id="resp_jq"
        )
    assert get_resource.await_args is not None
    options = get_resource.await_args.args[0]
    assert (
        options.project_endpoint == "https://acct.services.ai.azure.com/api/projects/p"
    )


@pytest.mark.asyncio
async def test_webhook_failed_response_sets_message() -> None:
    run = _run("run_fail")
    run.output = {"responseId": "resp_fail", "conversationId": "conv_1"}
    mock_ocean = _ocean()
    get_resource = AsyncMock(
        return_value={
            "id": "resp_fail",
            "status": "failed",
            "error": {"message": "model overloaded"},
        }
    )
    with (
        patch("azure_integration.foundry.helpers.invoke_completion.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.asyncio.sleep",
            AsyncMock(),
        ),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.ResponsesExporter"
        ) as exporter_cls,
        patch(
            "azure_integration.foundry.helpers.invoke_completion.foundry_client_for_run",
            _mock_foundry_client_for_run,
        ),
        patch(
            "azure_integration.foundry.stream_manager.get_stream_manager"
        ) as mock_manager,
        patch(
            "azure_integration.foundry.helpers.invoke_completion.sync_invoke_catalog_for_run",
            AsyncMock(),
        ),
    ):
        exporter_cls.return_value.get_resource = get_resource
        mock_manager.return_value.untrack_for_run = AsyncMock()
        await complete_invoke_run_from_webhook(
            run, event_type="response.failed", response_id="resp_fail"
        )
    assert (
        mock_ocean.port_client.report_run_completed.await_args.kwargs["message"]
        == "model overloaded"
    )


@pytest.mark.asyncio
async def test_complete_invalid_response_body_still_closes() -> None:
    run = _run("run_bad_body")
    mock_ocean = _ocean()
    with (
        patch("azure_integration.foundry.helpers.invoke_completion.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.stream_manager.get_stream_manager"
        ) as mock_manager,
        patch(
            "azure_integration.foundry.helpers.invoke_completion.sync_invoke_catalog_for_run",
            AsyncMock(),
        ),
    ):
        mock_manager.return_value.untrack_for_run = AsyncMock()
        assert await complete_invoke_run_for_response(
            run,
            response_id="resp_bad",
            response_body={"usage": "not-a-dict"},
            success=True,
            source="test",
        )
    assert run.output.get("responseId") == "resp_bad"
    mock_ocean.port_client.report_run_completed.assert_awaited_once()


@pytest.mark.asyncio
async def test_catalog_sync_skips_missing_conversation_and_stamps_agent() -> None:
    arm_id = (
        "/subscriptions/s/resourceGroups/rg/providers/"
        "Microsoft.CognitiveServices/accounts/acct/projects/p"
    )
    run = _run("run_catalog")
    assert run.config is not None
    run.config.integrationActionExecutionProperties.update({"agentId": "agent-1"})
    run.output = {"conversationId": "conv_missing", "projectArmId": arm_id}
    mock_ocean = MagicMock()
    mock_ocean.register_raw = AsyncMock()
    mock_ocean.port_client.post_run_log = AsyncMock()
    get_conv = AsyncMock(return_value=None)
    with (
        patch("azure_integration.foundry.helpers.invoke_completion.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.foundry_client_for_run",
            _mock_foundry_client_for_run,
        ),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.ConversationsExporter"
        ) as conv_exporter,
    ):
        conv_exporter.return_value.get_resource = get_conv
        await sync_invoke_catalog_for_run(
            run,
            response_id="resp_1",
            response_body={"id": "resp_1", "status": "completed"},
        )
    mock_ocean.register_raw.assert_awaited_once()
    kind, rows = mock_ocean.register_raw.await_args.args
    assert kind == ObjectKind.FOUNDRY_RESPONSE
    assert rows[0]["__foundryAgentId"] == "agent-1"
    assert rows[0]["__foundryProjectId"] == arm_id


@pytest.mark.asyncio
async def test_catalog_sync_attaches_latest_response_on_conversation() -> None:
    arm_id = (
        "/subscriptions/s/resourceGroups/rg/providers/"
        "Microsoft.CognitiveServices/accounts/acct/projects/p"
    )
    run = _run("run_catalog_conv")
    run.output = {"conversationId": "conv_1", "projectArmId": arm_id}
    mock_ocean = MagicMock()
    mock_ocean.register_raw = AsyncMock()
    mock_ocean.port_client.post_run_log = AsyncMock()
    with (
        patch("azure_integration.foundry.helpers.invoke_completion.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.foundry_client_for_run",
            _mock_foundry_client_for_run,
        ),
        patch(
            "azure_integration.foundry.helpers.invoke_completion.ConversationsExporter"
        ) as conv_exporter,
    ):
        conv_exporter.return_value.get_resource = AsyncMock(
            return_value={"id": "conv_1", "object": "conversation"}
        )
        await sync_invoke_catalog_for_run(
            run,
            response_id="resp_1",
            response_body={
                "id": "resp_1",
                "status": "completed",
                "created_at": 1741900000,
            },
        )
    assert mock_ocean.register_raw.await_count == 2
    conv_call = mock_ocean.register_raw.await_args_list[0]
    assert conv_call.args[0] == ObjectKind.FOUNDRY_CONVERSATION
    assert conv_call.args[1][0]["__latestResponse"]["status"] == "completed"
