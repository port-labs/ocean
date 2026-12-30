from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
from port_ocean.core.models import (
    ActionRun,
    ActionRunStatus,
    IntegrationActionInvocationPayload,
    IntegrationRun,
)

from actions.abstract_executor import AbstractCopilotExecutor, CopilotActionError
from clients.retry_transport import AgentTasksBudget

ACCESS_HINT = (
    "Check the names you gave, and that githubToken can access the repository "
    "with the permission 'Agent tasks: Read and write'."
)


class _Executor(AbstractCopilotExecutor):
    ACTION_NAME = "test_action"

    async def execute(self, run: IntegrationRun) -> None:
        return None


def _action_run() -> ActionRun:
    return ActionRun(
        id="run-1",
        status=ActionRunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier="trigger_agent"),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="installation",
            integrationActionType="trigger_agent",
            integrationActionExecutionProperties={},
        ),
    )


@pytest.mark.parametrize(
    "status, kwargs, expected",
    [
        (400, {"json": {"message": "model not found"}}, "model not found"),
        (403, {"json": {"message": "Forbidden."}}, f"Forbidden. {ACCESS_HINT}"),
        (404, {"json": {"message": "Not Found"}}, f"Not Found. {ACCESS_HINT}"),
        (403, {"json": {"message": "API rate limit hit"}}, "API rate limit hit"),
        (500, {"text": "oops"}, "oops"),
        (500, {"json": ["unexpected"]}, '["unexpected"]'),
        (500, {}, "HTTP 500"),
    ],
)
def test_error_from_response(
    status: int, kwargs: dict[str, Any], expected: str
) -> None:
    request = httpx.Request("POST", "https://api.github.com/agents")
    response = httpx.Response(status, request=request, **kwargs)
    error = httpx.HTTPStatusError("failed", request=request, response=response)

    result = CopilotActionError.from_http_error(error, "Could not start", "Failed")

    assert str(result) == f"Could not start: {expected}"
    assert result.status_label == "Failed"


def test_error_without_response() -> None:
    result = CopilotActionError.from_http_error(
        httpx.ConnectError("down"), "Oops", "Failed"
    )

    assert str(result) == "Oops: ConnectError('down')"


@pytest.mark.parametrize(
    "resource, remaining, resets_in, expected",
    [
        ("mission_control", 5, 40, 0),
        ("mission_control", 4, 40, 40),
        ("mission_control", 0, 40, 40),
        ("mission_control", 0, -1, 0),
        ("core", 0, 40, 0),
    ],
)
async def test_runs_are_held_while_few_agent_task_requests_are_left(
    resource: str, remaining: int, resets_in: int, expected: float
) -> None:
    executor = _Executor()
    executor.client = MagicMock(agent_tasks_budget=AgentTasksBudget())
    executor.client.agent_tasks_budget.record(
        {
            "x-ratelimit-resource": resource,
            "x-ratelimit-remaining": str(remaining),
            "x-ratelimit-reset": str(1000 + resets_in),
        }
    )

    with patch("clients.retry_transport.time.time", return_value=1000.0):
        wait = await executor.get_remaining_seconds_until_rate_limit(_action_run())
        held = await executor.is_close_to_rate_limit(_action_run())

    assert (held, wait) == (expected > 0, expected)
