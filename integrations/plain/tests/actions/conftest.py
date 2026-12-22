from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.core.models import (
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)


def make_run(action_name: str, execution_properties: dict[str, Any]) -> WorkflowNodeRun:
    return WorkflowNodeRun(  # type: ignore[call-arg]
        id="run-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="test-installation-id",
            integrationProvider="plain",
            integrationInvocationType=action_name,
            integrationActionExecutionProperties=execution_properties,
        ),
    )


@pytest.fixture
def mock_port_client() -> MagicMock:
    client = MagicMock()
    client.post_run_log = AsyncMock()
    client.report_run_completed = AsyncMock()
    return client


@pytest.fixture
def mock_plain_client() -> MagicMock:
    client = MagicMock()
    client.execute_mutation = AsyncMock(return_value={})
    client.get_thread_field_schemas = AsyncMock(return_value={})
    client.get_thread_customer_id = AsyncMock(return_value="c_1")
    return client


def create_executor(executor_cls: type[Any], plain_client: MagicMock) -> Any:
    with patch(
        "actions.abstract_plain_executor.PlainClient", return_value=plain_client
    ):
        return executor_cls()
