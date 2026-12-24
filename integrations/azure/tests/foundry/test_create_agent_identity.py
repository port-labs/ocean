from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import Response
from pytest_httpx import HTTPXMock

from port_ocean.core.models import (
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)

from azure_integration.foundry.actions.create_agent_executor import CreateAgentExecutor
from azure_integration.foundry.clients.http.foundry_client import FoundryHttpClient

_PROJECT = "https://acct.services.ai.azure.com/api/projects/demo"
_AGENT_RESPONSE = {
    "id": "agent-1",
    "name": "demo-agent",
    "definition": {"kind": "prompt", "model": "gpt-4o"},
}


def _run() -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id="run-create",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="azure",
            integrationProvider="azure",
            integrationInvocationType="create_agent",
            integrationActionExecutionProperties={
                "projectEndpoint": _PROJECT,
                "name": "demo-agent",
                "model": "gpt-4o",
                "instructions": "Hello",
            },
        ),
    )


@pytest.mark.asyncio
async def test_create_agent_runs_as_the_user(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        method="POST",
        json=_AGENT_RESPONSE,
        is_reusable=True,
    )

    integration_client = FoundryHttpClient(access_token="integration-token")
    user_client = FoundryHttpClient(access_token="user-token")
    executor = CreateAgentExecutor()
    executor.client = integration_client

    @asynccontextmanager
    async def _api_client_for_run(_run: WorkflowNodeRun):
        yield user_client

    executor._api_client_for_run = _api_client_for_run  # type: ignore[method-assign]

    mock_ocean = MagicMock()
    mock_ocean.port_client.post_run_log = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()
    mock_ocean.register_raw = AsyncMock()

    with (
        patch("azure_integration.foundry.actions.create_agent_executor.ocean", mock_ocean),
        patch("azure_integration.foundry.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "azure_integration.foundry.actions.create_agent_executor.prepare_agent_for_catalog",
            AsyncMock(return_value={"id": "agent-1", "name": "demo-agent"}),
        ),
    ):
        await executor.execute(_run())

    requests = httpx_mock.get_requests()
    assert requests
    assert {request.headers.get("Authorization") for request in requests} == {
        "Bearer user-token"
    }
    await integration_client.close()
    await user_client.close()
