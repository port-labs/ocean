from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context

from gcp_core.actions.agent_runtime import A2A_POST_QUOTA, QUERY_QUOTA
from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter

ENGINE = "projects/p/locations/us-east1/reasoningEngines/1"
OTHER_REGION = "projects/p/locations/us-west1/reasoningEngines/1"


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


@pytest.fixture
def limiters() -> Generator[dict[Any, FixedWindowLimiter], None, None]:
    with patch.dict("gcp_core.actions.agent_runtime._LIMITERS", clear=True):
        from gcp_core.actions.agent_runtime import _LIMITERS

        yield _LIMITERS


async def full(quota_id: str, limiters: dict[Any, FixedWindowLimiter]) -> None:
    limiter = FixedWindowLimiter(max_rate=1, time_period=60)
    await limiter.record()
    limiters[(quota_id, "p", "us-east1")] = limiter


def executor_for(action: str) -> Any:
    from gcp_core.actions.registry import register_action_executors

    registered: list[Any] = []
    with patch("gcp_core.actions.registry.ocean", new=MagicMock()) as mock_ocean:
        mock_ocean.register_action_executor.side_effect = registered.append
        register_action_executors()
    return next(one for one in registered if one.ACTION_NAME == action)


def run_on(engine: Any) -> MagicMock:
    return MagicMock(execution_properties={"agentRuntime": engine})


@pytest.mark.parametrize(
    "action, quota_id, limited",
    [
        ("trigger_agent", A2A_POST_QUOTA, True),
        ("trigger_agent", QUERY_QUOTA, True),
        ("cancel_agent_task", A2A_POST_QUOTA, True),
        ("cancel_agent_task", QUERY_QUOTA, False),
        ("get_agent_task", A2A_POST_QUOTA, False),
        ("delete_agent_session", A2A_POST_QUOTA, False),
    ],
)
async def test_a_run_is_held_back_only_by_a_quota_it_counts_against(
    limiters: Any, action: str, quota_id: str, limited: bool
) -> None:
    await full(quota_id, limiters)
    executor = executor_for(action)

    seconds = await executor.get_remaining_seconds_until_rate_limit(run_on(ENGINE))

    assert await executor.is_close_to_rate_limit(run_on(ENGINE)) is limited
    assert (59 < seconds <= 60) if limited else seconds == 0


@pytest.mark.parametrize("engine", [OTHER_REGION, "not a resource name", None])
async def test_a_run_that_does_not_share_the_full_quota_goes_ahead(
    limiters: Any, engine: Any
) -> None:
    await full(A2A_POST_QUOTA, limiters)
    executor = executor_for("trigger_agent")

    assert await executor.is_close_to_rate_limit(run_on(engine)) is False


async def test_a_limited_run_is_delayed_by_ocean_and_then_executed(
    limiters: Any,
) -> None:
    from port_ocean.core.handlers.actions import execution_manager
    from port_ocean.core.handlers.actions.execution_manager import ExecutionManager

    limiter = FixedWindowLimiter(max_rate=1, time_period=0.2)
    await limiter.record()
    limiters[(A2A_POST_QUOTA, "p", "us-east1")] = limiter
    executor = executor_for("cancel_agent_task")
    manager = ExecutionManager(
        webhook_manager=MagicMock(),
        signal_handler=MagicMock(),
        runs_buffer_high_watermark=1,
        workers_count=1,
        poll_check_interval_seconds=1,
        visibility_timeout_ms=1000,
        max_wait_seconds_before_shutdown=1,
    )
    manager._actions_executors = {"cancel_agent_task": executor}
    run = run_on(ENGINE)
    run.action_type = "cancel_agent_task"
    port_client = MagicMock(
        post_run_log=AsyncMock(),
        acknowledge_run=AsyncMock(),
        report_run_completed=AsyncMock(),
    )

    with (
        patch.object(execution_manager, "ocean", MagicMock(port_client=port_client)),
        patch.object(executor, "execute", AsyncMock()) as execute,
    ):
        await manager._execute_run(run)

    labels = [
        call.kwargs.get("status_label")
        for call in port_client.post_run_log.await_args_list
    ]
    assert labels == ["Rate limited"]
    execute.assert_awaited_once_with(run)
