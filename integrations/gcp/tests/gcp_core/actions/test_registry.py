import json
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


def test_every_action_in_the_spec_has_an_executor_under_the_same_name() -> None:
    """The manager routes on the spec's name. A name that drifts is not a startup error: the run
    is queued against a missing executor, swallowed, and never acknowledged or failed.
    """
    from gcp_core.actions.registry import register_action_executors

    spec = json.loads(Path(".port/spec.json").read_text())
    declared = {action["name"] for action in spec["actions"]}
    registered: list[Any] = []

    with patch("gcp_core.actions.registry.ocean", new=MagicMock()) as mock_ocean:
        mock_ocean.register_action_executor.side_effect = registered.append
        register_action_executors()

    assert {executor.ACTION_NAME for executor in registered} == declared
    assert len(registered) == len(declared)


async def test_the_rate_limit_hooks_let_every_run_through() -> None:
    """The framework waits on these before acknowledging a run, so a true reading with no wait
    would spin the backoff loop instead of executing."""
    from gcp_core.actions.abstract_executor import AbstractGCPExecutor

    class _Executor(AbstractGCPExecutor):
        ACTION_NAME = "test_only"

        async def execute(self, run: Any) -> None:
            return None

    executor = _Executor()
    run = MagicMock()

    assert await executor.is_close_to_rate_limit(run) is False
    assert await executor.get_remaining_seconds_until_rate_limit(run) == 0.0
    assert executor.WEBHOOK_PROCESSOR_CLASS is None
