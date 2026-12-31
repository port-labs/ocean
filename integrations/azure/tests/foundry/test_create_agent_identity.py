from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_httpx import HTTPXMock

from port_ocean.core.models import (
    IntegrationRun,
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


@asynccontextmanager
async def _user_api_client_for_run(
    user_client: FoundryHttpClient, _run: IntegrationRun
) -> AsyncIterator[FoundryHttpClient]:
    yield user_client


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

    mock_ocean = MagicMock()
    mock_ocean.port_client.post_run_log = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()
    mock_ocean.register_raw = AsyncMock()

    def _patched_api_client_for_run(
        run: IntegrationRun,
    ) -> AbstractAsyncContextManager[FoundryHttpClient]:
        return _user_api_client_for_run(user_client, run)

    with (
        patch.object(
            executor,
            "_api_client_for_run",
            new=_patched_api_client_for_run,
        ),
        patch(
            "azure_integration.foundry.actions.create_agent_executor.ocean", mock_ocean
        ),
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
