import asyncio
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, call, patch

import httpx
import pytest
from port_ocean.context.event import EventType, event
from port_ocean.core.models import (
    ActionRun,
    ActionRunStatus,
    IntegrationActionInvocationPayload,
    IntegrationRun,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)

from actions.abstract_executor import AbstractCopilotExecutor, copilot_errors
from actions.exceptions import CopilotActionError
from clients.exceptions import OrganizationNotFoundError

KIND = "copilot-agent-task"
REQUEST = httpx.Request("POST", "https://api.github.com/agents")


class _Executor(AbstractCopilotExecutor):
    ACTION_NAME = "test_action"

    async def execute(self, run: IntegrationRun) -> None:
        return None


@pytest.fixture
def mock_ocean() -> Iterator[MagicMock]:
    with patch("actions.abstract_executor.ocean") as mock:
        mock.port_client.post_run_log = AsyncMock()
        mock.integration.port_app_config_handler.get_port_app_config = AsyncMock()
        mock.register_raw = AsyncMock()
        yield mock


@pytest.fixture
def mock_sleep() -> Iterator[AsyncMock]:
    with patch("actions.abstract_executor.asyncio.sleep", AsyncMock()) as mock:
        yield mock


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


def _workflow_run() -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id="run-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="installation",
            integrationProvider="github-copilot",
            integrationInvocationType="trigger_agent",
            integrationActionExecutionProperties={},
        ),
    )


def _status_error(status: int, **kwargs: Any) -> httpx.HTTPStatusError:
    response = httpx.Response(status, request=REQUEST, **kwargs)
    return httpx.HTTPStatusError("failed", request=REQUEST, response=response)


HINTS = {403: "Check the access.", 404: "Check the name."}


def _message_of(error: Exception) -> str:
    with pytest.raises(CopilotActionError) as raised:
        with copilot_errors("Could not start", "Start failed", HINTS):
            raise error
    assert raised.value.status_label == "Start failed"
    assert raised.value.__cause__ is error
    return str(raised.value)


@pytest.mark.parametrize(
    "status, kwargs, expected",
    [
        (
            400,
            {
                "json": {
                    "error_code": "upstream_invalid_argument",
                    "message": "model not found",
                }
            },
            "Could not start: model not found",
        ),
        (
            401,
            {"json": {"message": "Bad credentials"}},
            "Could not start: Bad credentials. GitHub rejected githubToken.",
        ),
        (
            403,
            {"json": {"message": "Resource not accessible."}},
            "Could not start: Resource not accessible. Check the access.",
        ),
        (
            403,
            {"json": {"message": "You have exceeded a secondary rate limit"}},
            "Could not start: You have exceeded a secondary rate limit. "
            "GitHub's rate limit was still exceeded.",
        ),
        (
            404,
            {"json": {"error_code": "not_found", "message": "not found"}},
            "Could not start: not found. Check the name.",
        ),
        (
            404,
            {"json": {"message": "Not Found"}},
            "Could not start: Not Found. Check the name.",
        ),
        (
            404,
            {
                "json": {
                    "error_code": "upstream_not_found",
                    "message": "specified custom agent not found",
                }
            },
            "Could not start: specified custom agent not found",
        ),
        (
            404,
            {
                "json": {
                    "message": "specified custom agent not found",
                    "errors": {"error_code": "upstream_not_found"},
                }
            },
            "Could not start: specified custom agent not found",
        ),
        (
            422,
            {
                "json": {
                    "message": "Validation Failed",
                    "errors": [
                        {"message": "base_ref is invalid"},
                        {"message": "Validation Failed"},
                        {"field": "prompt"},
                        "prompt is too long",
                    ],
                }
            },
            "Could not start: Validation Failed; base_ref is invalid; prompt is too long",
        ),
        (502, {"text": "x" * 600}, "Could not start: " + "x" * 500),
        (500, {"json": ["unexpected"]}, 'Could not start: ["unexpected"]'),
        (500, {}, "Could not start: HTTP 500"),
    ],
)
def test_error_message_from_response(
    status: int, kwargs: dict[str, Any], expected: str
) -> None:
    assert _message_of(_status_error(status, **kwargs)) == expected


def test_error_message_without_hints() -> None:
    with pytest.raises(CopilotActionError) as raised:
        with copilot_errors("Could not start"):
            raise _status_error(403, json={"message": "Forbidden"})

    assert str(raised.value) == "Could not start: Forbidden"


@pytest.mark.parametrize(
    "error, expected",
    [
        (httpx.ReadTimeout("slow"), "GitHub didn't answer in time"),
        (httpx.ConnectError("secret url"), "could not reach GitHub (ConnectError)"),
        (OrganizationNotFoundError("'acme' was not found"), "'acme' was not found"),
        (
            ValueError("githubOrganization must be set"),
            "githubOrganization must be set",
        ),
    ],
)
def test_error_message_without_response(error: Exception, expected: str) -> None:
    assert _message_of(error) == f"Could not start: {expected}"


@pytest.mark.parametrize(
    "error", [CopilotActionError("already explained"), KeyError("bug")]
)
def test_other_errors_pass_through(error: Exception) -> None:
    with pytest.raises(type(error)) as raised:
        with copilot_errors("Could not start"):
            raise error
    assert raised.value is error


async def test_rate_limited_call_is_retried(
    mock_ocean: MagicMock, mock_sleep: AsyncMock
) -> None:
    run = _workflow_run()
    request = AsyncMock(
        side_effect=[_status_error(429, headers={"retry-after": "7"}), "task"]
    )

    assert await _Executor().retry_when_rate_limited(run, request) == "task"

    mock_sleep.assert_awaited_once_with(7.0)
    mock_ocean.port_client.post_run_log.assert_awaited_once_with(
        run,
        "GitHub's rate limit is exceeded, retrying in 7 seconds",
        level="WARNING",
        status_label="Rate limited",
        should_raise=False,
    )


async def test_rate_limit_retries_are_bounded(
    mock_ocean: MagicMock, mock_sleep: AsyncMock
) -> None:
    error = _status_error(
        403, json={"message": "You have exceeded a secondary rate limit"}
    )
    request = AsyncMock(side_effect=error)

    with pytest.raises(httpx.HTTPStatusError) as raised:
        await _Executor().retry_when_rate_limited(_action_run(), request)

    assert raised.value is error
    assert request.await_count == 4
    assert mock_sleep.await_args_list == [call(60.0), call(120.0), call(240.0)]


@pytest.mark.parametrize(
    "error",
    [
        _status_error(502),
        _status_error(403, json={"message": "Resource not accessible"}),
        httpx.ReadTimeout("slow"),
    ],
)
async def test_other_failures_are_not_retried(
    mock_ocean: MagicMock, mock_sleep: AsyncMock, error: Exception
) -> None:
    request = AsyncMock(side_effect=error)

    with pytest.raises(type(error)):
        await _Executor().retry_when_rate_limited(_action_run(), request)

    request.assert_awaited_once()
    mock_sleep.assert_not_awaited()


async def test_upsert_runs_in_http_event_after_config_load(
    mock_ocean: MagicMock,
) -> None:
    steps: list[str] = []

    async def load_config(use_cache: bool) -> None:
        steps.append("config")

    async def register_raw(kind: str, raws: list[dict[str, Any]]) -> None:
        steps.append(event.event_type)

    mock_ocean.integration.port_app_config_handler.get_port_app_config.side_effect = (
        load_config
    )
    mock_ocean.register_raw.side_effect = register_raw

    await _Executor().register_entity(KIND, [{"id": "1"}], _action_run())

    assert steps == ["config", EventType.HTTP_REQUEST]
    mock_ocean.register_raw.assert_awaited_once_with(KIND, [{"id": "1"}])


async def test_nothing_to_upsert(mock_ocean: MagicMock) -> None:
    await _Executor().register_entity(KIND, [], _action_run())

    mock_ocean.register_raw.assert_not_awaited()


async def test_failed_upsert_is_only_logged_and_posted(mock_ocean: MagicMock) -> None:
    mock_ocean.register_raw.side_effect = RuntimeError("mapping broke")

    await _Executor().register_entity(KIND, [{"id": "1"}], _action_run())

    posted = mock_ocean.port_client.post_run_log.await_args
    assert "mapping broke" in posted.args[1]
    assert posted.kwargs["level"] == "WARNING"


async def test_cancellation_during_upsert_passes_through(
    mock_ocean: MagicMock,
) -> None:
    mock_ocean.register_raw.side_effect = asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await _Executor().register_entity(KIND, [{"id": "1"}], _action_run())


async def test_failing_run_log_does_not_raise(mock_ocean: MagicMock) -> None:
    mock_ocean.port_client.post_run_log.side_effect = httpx.ConnectError("down")

    await _Executor().post_log(_action_run(), "Started")
