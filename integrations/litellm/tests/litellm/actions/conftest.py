from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)

from litellm.config.port_app_config import LitellmPortAppConfig

MCP_SERVERS = [
    {"server_id": "srv-jira", "alias": "jira", "server_name": "Jira"},
    {"server_id": "srv-slack", "alias": "slack", "server_name": "Slack"},
]


def make_run(action: str, properties: dict[str, Any]) -> WorkflowNodeRun:
    return WorkflowNodeRun(
        identifier="run-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="test-installation",
            integrationProvider="litellm",
            integrationInvocationType=action,
            integrationActionExecutionProperties=properties,
        ),
    )


def make_action_run(action: str, properties: dict[str, Any]) -> ActionRun:
    return ActionRun(
        id="run-2",
        status=RunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier=action),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="test-installation",
            integrationActionType=action,
            integrationActionExecutionProperties=properties,
        ),
    )


def agent_mapping(include_disabled: bool = False) -> LitellmPortAppConfig:
    return LitellmPortAppConfig.parse_obj(
        {
            "resources": [
                {
                    "kind": "agent",
                    "selector": {"query": "true", "includeDisabled": include_disabled},
                    "port": {
                        "entity": {
                            "mappings": {
                                "identifier": ".agent_id",
                                "blueprint": '"litellmAgent"',
                            }
                        }
                    },
                }
            ]
        }
    )


@pytest.fixture
def client() -> Iterator[MagicMock]:
    """The LiteLLM client every executor gets from the factory."""
    fake = MagicMock()
    fake.send_api_request = AsyncMock()
    fake.send_list_request = AsyncMock(return_value=MCP_SERVERS)
    with patch(
        "litellm.actions.abstract_executor.create_litellm_client", return_value=fake
    ):
        yield fake


@asynccontextmanager
async def _no_event(*args: Any, **kwargs: Any) -> AsyncIterator[None]:
    yield


@pytest.fixture
def port_client() -> MagicMock:
    fake = MagicMock()
    fake.post_run_log = AsyncMock()
    fake.report_run_completed = AsyncMock()
    return fake


@pytest.fixture
def ocean_mocks(port_client: MagicMock) -> Iterator[MagicMock]:
    """Patch `ocean` in every action module so executors and the base share it."""
    shared = MagicMock()
    shared.port_client = port_client
    shared.register_raw = AsyncMock()
    shared.unregister_raw = AsyncMock()
    shared.integration.port_app_config_handler.get_port_app_config = AsyncMock(
        return_value=agent_mapping()
    )
    modules = [
        "litellm.actions.abstract_executor",
        "litellm.actions.a2a",
        "litellm.actions.create_agent_executor",
        "litellm.actions.trigger_agent_executor",
        "litellm.actions.get_task_executor",
        "litellm.actions.update_agent_executor",
    ]
    patches = [patch(f"{module}.ocean", shared) for module in modules]
    patches.append(
        patch("litellm.actions.abstract_executor.event_context", cast(Any, _no_event))
    )
    for active in patches:
        active.start()
    yield shared
    for active in reversed(patches):
        active.stop()
