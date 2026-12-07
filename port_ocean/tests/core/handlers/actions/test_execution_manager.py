import asyncio
from typing import Any
import uuid
from datetime import datetime, timedelta
from unittest.mock import ANY, AsyncMock, MagicMock, patch
from fastapi import APIRouter, FastAPI
from loguru import logger
from pydantic.v1 import BaseModel
import pytest
import httpx
from port_ocean.clients.port.authentication import PortAuthentication
from port_ocean.clients.port.client import PortClient
from port_ocean.context.ocean import PortOceanContext
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.actions.execution_manager import (
    DEFAULT_FAILURE_STATUS_LABEL,
    ExecutionManager,
    GLOBAL_SOURCE,
    RATE_LIMITED_STATUS_LABEL,
)
from port_ocean.core.handlers.queue.local_queue import LocalQueue
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.handlers.webhook.processor_manager import (
    LiveEventsProcessorManager,
)
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunKind,
    ActionRunStatus,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)
from port_ocean.exceptions.execution_manager import (
    ActionExecutionError,
    DuplicateActionExecutorError,
    RunAlreadyAcknowledgedError,
)
from port_ocean.exceptions.identity_propagation import UserAuthRequiredError
from port_ocean.ocean import Ocean
from port_ocean.utils.signal import SignalHandler


def generate_mock_action_run(
    action_type: str = "test_action",
    action_identifier: str = "test-action-identifier",
    integrationActionExecutionProperties: dict[str, Any] | None = None,
) -> ActionRun:
    if integrationActionExecutionProperties is None:
        integrationActionExecutionProperties = {}
    return ActionRun(
        id=f"test-run-id-{uuid.uuid4()}",
        status=ActionRunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier=action_identifier),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="test-installation-id",
            integrationActionType=action_type,
            integrationActionExecutionProperties=integrationActionExecutionProperties,
        ),
    )


def generate_mock_wf_node_run(
    action_type: str = "test_action",
    integrationActionExecutionProperties: dict[str, Any] | None = None,
    run_id: str | None = None,
    node_uid: str = "test-node-uid",
) -> WorkflowNodeRun:
    if integrationActionExecutionProperties is None:
        integrationActionExecutionProperties = {}
    return WorkflowNodeRun(
        id=run_id or f"test-wf-node-run-id-{uuid.uuid4()}",
        node_uid=node_uid,
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="test-installation-id",
            integrationProvider="gitlab",
            integrationInvocationType=action_type,
            integrationActionExecutionProperties=integrationActionExecutionProperties,
        ),
        output={},
    )


@pytest.fixture
def mock_port_client() -> MagicMock:
    mock_port_client = MagicMock(spec=PortClient)
    mock_port_client.claim_pending_runs = AsyncMock(return_value=[])
    mock_port_client.acknowledge_run = AsyncMock()
    mock_port_client.get_run_by_external_id = AsyncMock()
    mock_port_client.patch_run = AsyncMock()
    mock_port_client.post_run_log = AsyncMock()
    mock_port_client.claim_pending_wf_node_runs = AsyncMock(return_value=[])
    mock_port_client.acknowledge_wf_node_run = AsyncMock()
    mock_port_client.get_wf_node_run_by_external_id = AsyncMock()
    mock_port_client.patch_wf_node_run = AsyncMock()
    mock_port_client.post_wf_node_run_logs = AsyncMock()
    mock_port_client.claim_pending_runs = AsyncMock(return_value=[])
    mock_port_client.acknowledge_run = AsyncMock()
    mock_port_client.post_run_log = AsyncMock()
    mock_port_client.report_run_completed = AsyncMock()
    mock_port_client.auth = AsyncMock(spec=PortAuthentication)
    mock_port_client.auth.is_machine_user = AsyncMock(return_value=True)
    return mock_port_client


@pytest.fixture
def mock_ocean(mock_port_client: PortClient) -> Ocean:
    ocean_mock = MagicMock(spec=Ocean)
    ocean_mock.config = MagicMock()
    ocean_mock.port_client = mock_port_client
    ocean_mock.integration_router = APIRouter()
    ocean_mock.fast_api_app = FastAPI()
    ocean_mock.integration = MagicMock()
    ocean_mock.integration.port_app_config_handler.get_port_app_config = AsyncMock()
    return ocean_mock


@pytest.fixture(autouse=True)
def mock_ocean_context(
    monkeypatch: pytest.MonkeyPatch, mock_ocean: Ocean
) -> PortOceanContext:
    mock_ocean_context = PortOceanContext(mock_ocean)
    mock_ocean_context._app = mock_ocean
    monkeypatch.setattr(
        "port_ocean.core.handlers.actions.execution_manager.ocean", mock_ocean_context
    )
    return mock_ocean_context


@pytest.fixture
def mock_webhook_manager() -> MagicMock:
    return MagicMock(spec=LiveEventsProcessorManager)


@pytest.fixture
def mock_signal_handler() -> MagicMock:
    return MagicMock(spec=SignalHandler)


@pytest.fixture
def mock_test_executor() -> MagicMock:
    mock_executor = MagicMock(spec=AbstractExecutor)
    mock_executor.ACTION_NAME = "test_action"
    mock_executor.WEBHOOK_PROCESSOR_CLASS = None
    mock_executor.WEBHOOK_PATH = None
    mock_executor._get_partition_key = AsyncMock(return_value=None)
    mock_executor.execute = AsyncMock(return_value=None)
    mock_executor.is_close_to_rate_limit = AsyncMock(return_value=False)
    mock_executor.get_remaining_seconds_until_rate_limit = AsyncMock(return_value=0.0)
    return mock_executor


@pytest.fixture
def mock_test_partition_executor() -> MagicMock:
    mock_executor = MagicMock(spec=AbstractExecutor)
    mock_executor.ACTION_NAME = "test_partition_action"
    mock_executor.WEBHOOK_PROCESSOR_CLASS = None
    mock_executor.WEBHOOK_PATH = None
    mock_executor._get_partition_key = AsyncMock(
        side_effect=lambda run: run.execution_properties.get(
            "partition_name", "default_partition"
        )
    )
    mock_executor.execute = AsyncMock(return_value=None)
    mock_executor.is_close_to_rate_limit = AsyncMock(return_value=False)
    mock_executor.get_remaining_seconds_until_rate_limit = AsyncMock(return_value=0.0)
    return mock_executor


@pytest.fixture
def execution_manager_without_executors(
    mock_webhook_manager: MagicMock, mock_signal_handler: MagicMock
) -> ExecutionManager:
    return ExecutionManager(
        webhook_manager=mock_webhook_manager,
        signal_handler=mock_signal_handler,
        workers_count=3,
        runs_buffer_high_watermark=100,
        poll_check_interval_seconds=5,
        visibility_timeout_ms=30,
        max_wait_seconds_before_shutdown=30,
    )


@pytest.fixture
def execution_manager(
    mock_webhook_manager: MagicMock,
    mock_signal_handler: MagicMock,
    mock_test_executor: MagicMock,
    mock_test_partition_executor: MagicMock,
) -> ExecutionManager:
    execution_manager = ExecutionManager(
        webhook_manager=mock_webhook_manager,
        signal_handler=mock_signal_handler,
        workers_count=3,
        runs_buffer_high_watermark=100,
        poll_check_interval_seconds=5,
        visibility_timeout_ms=30,
        max_wait_seconds_before_shutdown=30,
    )
    execution_manager.register_executor(mock_test_executor)
    execution_manager.register_executor(mock_test_partition_executor)
    return execution_manager


class TestExecutionManager:
    @pytest.mark.asyncio
    async def test_register_executor(
        self,
        execution_manager_without_executors: ExecutionManager,
        mock_webhook_manager: MagicMock,
        mock_test_executor: MagicMock,
    ) -> None:
        # Arrange
        mock_test_executor.WEBHOOK_PROCESSOR_CLASS = MagicMock(
            spec=AbstractWebhookProcessor
        )
        mock_test_executor.WEBHOOK_PATH = "/test-webhook"

        # Act
        execution_manager_without_executors.register_executor(mock_test_executor)

        # Assert
        assert (
            mock_test_executor.ACTION_NAME
            in execution_manager_without_executors._actions_executors
        )
        mock_webhook_manager.register_processor.assert_called_once_with(
            mock_test_executor.WEBHOOK_PATH,
            mock_test_executor.WEBHOOK_PROCESSOR_CLASS,
        )

    @pytest.mark.asyncio
    async def test_register_executor_should_raise_error_if_duplicate(
        self, execution_manager: ExecutionManager, mock_test_executor: MagicMock
    ) -> None:
        # Act & Assert
        with pytest.raises(
            DuplicateActionExecutorError,
            match="Executor for action 'test_action' is already registered",
        ):
            execution_manager.register_executor(mock_test_executor)

    @pytest.mark.asyncio
    async def test_execute_run_should_acknowledge_run_successfully(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        # Arrange
        mock_test_action_run = generate_mock_action_run()

        # Act & Assert
        with patch.object(
            execution_manager._actions_executors["test_action"], "execute"
        ) as mock_execute:
            await execution_manager._execute_run(mock_test_action_run)
            mock_port_client.acknowledge_run.assert_called_once_with(
                mock_test_action_run
            )
            mock_execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_execute_run_should_not_execute_run_if_acknowledge_conflicts(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        # Arrange
        mock_test_action_run = generate_mock_action_run()
        mock_port_client.acknowledge_run.side_effect = RunAlreadyAcknowledgedError()

        # Act
        with patch.object(
            execution_manager._actions_executors["test_action"], "execute"
        ) as mock_execute:
            await execution_manager._execute_run(mock_test_action_run)

            # Assert
            mock_port_client.acknowledge_run.assert_called_once_with(
                mock_test_action_run
            )
            mock_execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_execute_run_should_sleep_if_rate_limited(
        self,
        execution_manager_without_executors: ExecutionManager,
        mock_port_client: MagicMock,
        mock_test_executor: MagicMock,
    ) -> None:
        # Arrange
        few_seconds_away = datetime.now() + timedelta(seconds=0.1)
        mock_test_executor.is_close_to_rate_limit = AsyncMock(
            side_effect=lambda _: few_seconds_away > datetime.now()
        )
        mock_test_executor.get_remaining_seconds_until_rate_limit = AsyncMock(
            side_effect=lambda _: (few_seconds_away - datetime.now()).total_seconds()
        )
        execution_manager_without_executors.register_executor(mock_test_executor)
        mock_test_action_run = generate_mock_action_run()

        # Act
        await execution_manager_without_executors._execute_run(mock_test_action_run)

        # Assert
        mock_port_client.post_run_log.assert_called_with(
            mock_test_action_run,
            ANY,
            level="WARNING",
            status_label=RATE_LIMITED_STATUS_LABEL,
            should_raise=False,
        )
        mock_test_executor.is_close_to_rate_limit.assert_called_with(
            mock_test_action_run
        )
        mock_test_executor.get_remaining_seconds_until_rate_limit.assert_called_once_with(
            mock_test_action_run
        )

    @pytest.mark.asyncio
    async def test_get_queues_size_with_global_and_partition_queues(
        self, execution_manager: ExecutionManager
    ) -> None:
        # Arrange
        await execution_manager._global_queue.put(generate_mock_action_run())
        await execution_manager._global_queue.put(generate_mock_action_run())

        execution_manager._partition_queues["partition1"] = (
            execution_manager._global_queue.__class__()
        )
        await execution_manager._partition_queues["partition1"].put(
            generate_mock_action_run()
        )

        # Act
        size = await execution_manager._get_queues_size()

        # Assert
        assert size == 3

    @pytest.mark.asyncio
    async def test_add_run_to_queue_should_add_source_to_active_when_empty(
        self, execution_manager: ExecutionManager
    ) -> None:
        # Arrange
        run = generate_mock_action_run()

        # Act
        await execution_manager._add_run_to_queue(run, GLOBAL_SOURCE)

        # Assert
        assert await execution_manager._global_queue.size() == 1
        active_source = await execution_manager._active_sources.get()
        assert active_source == GLOBAL_SOURCE
        assert run.id in execution_manager._deduplication_set

    @pytest.mark.asyncio
    async def test_add_run_to_queue_should_not_add_source_when_queue_has_items(
        self, execution_manager: ExecutionManager
    ) -> None:
        # Arrange
        run1 = generate_mock_action_run()
        run2 = generate_mock_action_run()

        # Act & Assert
        await execution_manager._add_run_to_queue(run1, GLOBAL_SOURCE)

        with patch.object(execution_manager._active_sources, "put") as mock_add_source:
            await execution_manager._add_run_to_queue(run2, GLOBAL_SOURCE)
            mock_add_source.assert_not_called()

    @pytest.mark.asyncio
    async def test_add_run_to_queue_should_create_queue_if_not_exists(
        self, execution_manager: ExecutionManager
    ) -> None:
        # Arrange
        queue_name = "test_action:partition1"
        run = generate_mock_action_run()

        # Act
        await execution_manager._add_run_to_queue(run, queue_name)

        # Assert
        assert queue_name in execution_manager._partition_queues
        assert queue_name in execution_manager._queues_locks
        assert await execution_manager._partition_queues[queue_name].size() == 1

    @pytest.mark.asyncio
    async def test_handle_global_queue_once_should_process_run_and_remove_dedup(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        # Arrange
        run = generate_mock_action_run()
        await execution_manager._add_run_to_queue(
            run,
            GLOBAL_SOURCE,
        )

        # Act & Assert
        with patch.object(
            execution_manager._actions_executors["test_action"], "execute"
        ) as mock_execute:
            await execution_manager._handle_global_queue_once()

            assert run.id not in execution_manager._deduplication_set
            mock_port_client.acknowledge_run.assert_called_once_with(run)
            mock_execute.assert_called_once_with(run)

    @pytest.mark.asyncio
    async def test_worker_survives_a_run_that_fails_before_acknowledgement(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
        mock_test_executor: MagicMock,
    ) -> None:
        # Arrange
        failing_run = generate_mock_action_run()
        healthy_run = generate_mock_action_run()
        mock_test_executor.is_close_to_rate_limit.side_effect = [
            RuntimeError("No installation found for organization 'my-org'"),
            False,
        ]
        await execution_manager._add_run_to_queue(failing_run, GLOBAL_SOURCE)
        await execution_manager._add_run_to_queue(healthy_run, GLOBAL_SOURCE)

        async def handle_both_runs() -> None:
            with pytest.raises(RuntimeError):
                await execution_manager._handle_global_queue_once()
            await execution_manager._handle_global_queue_once()

        # Act
        await asyncio.create_task(handle_both_runs())

        # Assert
        mock_port_client.acknowledge_run.assert_called_once_with(healthy_run)
        mock_test_executor.execute.assert_called_once_with(healthy_run)

    @pytest.mark.asyncio
    async def test_handle_partition_queue_once_should_process_run(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        # Arrange
        partition_name = "test_action:partition1"
        run = generate_mock_action_run()
        await execution_manager._add_run_to_queue(
            run,
            partition_name,
        )

        # Act & Assert
        with patch.object(
            execution_manager._actions_executors["test_action"], "execute"
        ) as mock_execute:
            await execution_manager._handle_partition_queue_once(partition_name)

            assert run.id not in execution_manager._deduplication_set
            mock_port_client.acknowledge_run.assert_called_once_with(run)
            mock_execute.assert_called_once_with(run)

    @pytest.mark.asyncio
    async def test_handle_global_queue_once_does_not_commit_on_timeout(
        self, execution_manager: ExecutionManager
    ) -> None:
        await execution_manager._handle_global_queue_once()

    @pytest.mark.asyncio
    async def test_handle_partition_queue_once_does_not_commit_on_timeout(
        self, execution_manager: ExecutionManager
    ) -> None:
        partition_name = "test_action:empty-partition"
        execution_manager._partition_queues[partition_name] = LocalQueue()
        execution_manager._queues_locks[partition_name] = asyncio.Lock()

        await execution_manager._handle_partition_queue_once(partition_name)

    @pytest.mark.asyncio
    async def test_action_identifier_queue_count_tracks_queued_runs(
        self, execution_manager: ExecutionManager
    ) -> None:
        run = generate_mock_action_run()
        await execution_manager._add_run_to_queue(run, GLOBAL_SOURCE)

        assert execution_manager._buffer_queue_counts[RunKind.ACTION] == {
            "test-action-identifier": 1
        }

        await execution_manager._handle_global_queue_once()

        assert execution_manager._buffer_queue_counts[RunKind.ACTION] == {}

    @pytest.mark.asyncio
    async def test_workflow_buffer_queue_count_tracks_workflow_node_runs_separately(
        self, execution_manager: ExecutionManager
    ) -> None:
        run = generate_mock_wf_node_run()
        await execution_manager._add_run_to_queue(run, GLOBAL_SOURCE)

        assert execution_manager._buffer_queue_counts[RunKind.ACTION] == {}
        assert execution_manager._buffer_queue_counts[RunKind.WORKFLOW_NODE] == {
            run.buffer_utilization_key: 1
        }

        await execution_manager._handle_global_queue_once()

        assert execution_manager._buffer_queue_counts[RunKind.WORKFLOW_NODE] == {}

    @pytest.mark.asyncio
    async def test_poll_action_runs_excludes_saturated_action_identifiers(
        self, execution_manager: ExecutionManager, mock_port_client: MagicMock
    ) -> None:
        execution_manager._max_runs_buffer_util_pct_per_action = 2
        execution_manager._poll_check_interval_seconds = 0
        mock_port_client.claim_pending_runs.return_value = []

        for _ in range(2):
            await execution_manager._add_run_to_queue(
                generate_mock_action_run(), GLOBAL_SOURCE
            )

        polling_task = asyncio.create_task(execution_manager._poll_action_runs())
        await asyncio.sleep(0.1)
        await execution_manager._gracefully_cancel_task(polling_task)

        mock_port_client.claim_pending_runs.assert_called_with(
            limit=ANY,
            visibility_timeout_ms=execution_manager._visibility_timeout_ms,
            exclude_action_identifiers=["test-action-identifier"],
            exclude_wf_nodes_uid=[],
        )

    @pytest.mark.asyncio
    async def test_poll_action_runs_excludes_saturated_workflow_invocation_types(
        self, execution_manager: ExecutionManager, mock_port_client: MagicMock
    ) -> None:
        execution_manager._max_runs_buffer_util_pct_per_action = 2
        execution_manager._poll_check_interval_seconds = 0
        mock_port_client.claim_pending_runs.return_value = []

        run = generate_mock_wf_node_run(run_id="saturated-wf-run")
        limit = execution_manager._get_max_runs_buffer_util_per_action()
        assert limit is not None
        execution_manager._buffer_queue_counts[RunKind.WORKFLOW_NODE][
            run.buffer_utilization_key
        ] = limit

        polling_task = asyncio.create_task(execution_manager._poll_action_runs())
        await asyncio.sleep(0.1)
        await execution_manager._gracefully_cancel_task(polling_task)

        mock_port_client.claim_pending_runs.assert_called_with(
            limit=ANY,
            visibility_timeout_ms=execution_manager._visibility_timeout_ms,
            exclude_action_identifiers=[],
            exclude_wf_nodes_uid=[run.buffer_utilization_key],
        )

    @pytest.mark.asyncio
    async def test_poll_action_runs_should_respect_high_watermark(
        self, execution_manager: ExecutionManager, mock_port_client: MagicMock
    ) -> None:
        # Arrange
        execution_manager._high_watermark = 2
        for _ in range(3):
            await execution_manager._global_queue.put(generate_mock_action_run())

        mock_port_client.claim_pending_runs.return_value = []

        # Act
        polling_task: asyncio.Task[None] = asyncio.create_task(
            execution_manager._poll_action_runs()
        )
        await asyncio.sleep(0.1)
        await execution_manager._gracefully_cancel_task(polling_task)

        # Assert
        mock_port_client.claim_pending_runs.assert_not_called()

    @pytest.mark.asyncio
    async def test_poll_action_runs_should_poll_when_below_watermark(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        # Arrange
        execution_manager._high_watermark = 10
        execution_manager._poll_check_interval_seconds = 0
        mock_port_client.claim_pending_runs.side_effect = lambda limit, visibility_timeout_ms, exclude_action_identifiers=None, exclude_wf_nodes_uid=None: [
            generate_mock_action_run()
        ]

        # Act
        polling_task: asyncio.Task[None] = asyncio.create_task(
            execution_manager._poll_action_runs()
        )
        try:
            async with asyncio.timeout(2):
                while (
                    await execution_manager._global_queue.size()
                    < execution_manager._high_watermark
                ):
                    await asyncio.sleep(0)
        finally:
            await execution_manager._gracefully_cancel_task(polling_task)

        # Assert
        mock_port_client.claim_pending_runs.assert_called()
        assert (
            await execution_manager._global_queue.size()
            == execution_manager._high_watermark
        )

    @pytest.mark.parametrize(
        "generate_run",
        [generate_mock_action_run, generate_mock_wf_node_run],
        ids=["action_run", "workflow_node_run"],
    )
    @pytest.mark.asyncio
    async def test_poll_action_runs_should_ack_and_fail_unregistered_actions(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
        generate_run: Any,
    ) -> None:
        # Arrange
        execution_manager._high_watermark = 10
        execution_manager._poll_check_interval_seconds = 0
        unregistered_run = generate_run(action_type="unregistered_action")
        claim_count = 0

        async def claim_runs_once(
            limit: int,
            visibility_timeout_ms: int,
            exclude_action_identifiers: list[str] | None = None,
            exclude_wf_nodes_uid: list[str] | None = None,
        ) -> list[ActionRun | WorkflowNodeRun]:
            nonlocal claim_count
            claim_count += 1
            if claim_count == 1:
                return [unregistered_run]
            return []

        mock_port_client.claim_pending_runs.side_effect = claim_runs_once

        # Act
        polling_task: asyncio.Task[None] = asyncio.create_task(
            execution_manager._poll_action_runs()
        )
        await asyncio.sleep(0.1)
        await execution_manager._gracefully_cancel_task(polling_task)

        # Assert
        assert await execution_manager._get_queues_size() == 0
        mock_port_client.acknowledge_run.assert_called_once_with(unregistered_run)
        mock_port_client.report_run_completed.assert_called_once_with(
            unregistered_run,
            success=False,
            message="No executor registered for action type 'unregistered_action'",
            status_label=None,
            should_raise=False,
        )

    @pytest.mark.asyncio
    async def test_poll_action_runs_fails_when_encrypted_properties_cannot_decrypt(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        execution_manager._high_watermark = 10
        execution_manager._poll_check_interval_seconds = 0
        run = generate_mock_wf_node_run(
            integrationActionExecutionProperties={"api_token": "ciphertext"},
        )
        run.encrypted_properties = ["api_token"]
        claim_count = 0

        async def claim_runs_once(
            limit: int,
            visibility_timeout_ms: int,
            exclude_action_identifiers: list[str] | None = None,
            exclude_wf_nodes_uid: list[str] | None = None,
        ) -> list[ActionRun | WorkflowNodeRun]:
            nonlocal claim_count
            claim_count += 1
            if claim_count == 1:
                return [run]
            return []

        mock_port_client.claim_pending_runs.side_effect = claim_runs_once

        with patch(
            "port_ocean.core.handlers.actions.execution_manager.decrypt_encrypted_execution_properties",
            side_effect=ActionExecutionError(
                'Failed to decrypt execution property "api_token"'
                " (org clientSecret mismatch?)"
            ),
        ):
            polling_task: asyncio.Task[None] = asyncio.create_task(
                execution_manager._poll_action_runs()
            )
            await asyncio.sleep(0.1)
            await execution_manager._gracefully_cancel_task(polling_task)

        assert await execution_manager._get_queues_size() == 0
        mock_port_client.acknowledge_run.assert_called_once_with(run)
        mock_port_client.report_run_completed.assert_called_once_with(
            run,
            success=False,
            message='Failed to decrypt execution property "api_token" (org clientSecret mismatch?)',
            should_raise=False,
            status_label="Decrypt failed",
        )

    @pytest.mark.asyncio
    async def test_shutdown_should_cancel_polling_and_waits_for_workers(
        self,
        execution_manager: ExecutionManager,
    ) -> None:
        # Arrange
        execution_manager._max_wait_seconds_before_shutdown = 1.0
        await execution_manager.start_processing_action_runs()

        # Act
        assert execution_manager._polling_task is not None
        assert (
            not execution_manager._polling_task.done()
            or execution_manager._polling_task.cancelled()
        )
        assert not execution_manager._is_shutting_down.is_set()
        assert len(execution_manager._workers_pool) == 3
        await execution_manager.shutdown()

        # Assert
        assert execution_manager._is_shutting_down.is_set()
        assert execution_manager._polling_task.cancelled()
        assert len(execution_manager._workers_pool) == 0

    @pytest.mark.asyncio
    async def test_shutdown_should_not_acknowledge_runs_after_shutdown_started(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        # Arrange
        execution_manager._max_wait_seconds_before_shutdown = 1.0
        execution_manager._high_watermark = 50
        execution_manager._poll_check_interval_seconds = 0
        mock_port_client.claim_pending_runs.return_value = [
            generate_mock_action_run() for _ in range(10)
        ]
        await execution_manager.start_processing_action_runs()

        # Act
        ack_calls_count: int = mock_port_client.acknowledge_run.call_count
        await execution_manager.shutdown()

        # Assert
        assert mock_port_client.acknowledge_run.call_count == ack_calls_count

    @pytest.mark.asyncio
    async def test_global_and_partition_queues_concurrency(
        self,
        execution_manager_without_executors: ExecutionManager,
        mock_test_executor: MagicMock,
        mock_test_partition_executor: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        """Test that partition queues process sequentially while global queue processes concurrently"""

        # Arrange
        class RunMeasurement(BaseModel):
            start_time: datetime
            end_time: datetime

        partition1 = "partition1"
        partition2 = "partition2"
        partition1_queue_name = f"{mock_test_partition_executor.ACTION_NAME}:partition1"
        partition2_queue_name = f"{mock_test_partition_executor.ACTION_NAME}:partition2"
        run_measurements: dict[str, list[RunMeasurement]] = {
            partition1_queue_name: [],
            partition2_queue_name: [],
            GLOBAL_SOURCE: [],
        }

        execution_manager_without_executors._workers_count = 5
        execution_manager_without_executors._high_watermark = 20
        execution_manager_without_executors._poll_check_interval_seconds = 0
        execution_manager_without_executors._max_wait_seconds_before_shutdown = 1.0

        async def mock_execute(
            run: ActionRun,
        ) -> None:
            await asyncio.sleep(0.1)
            return None

        mock_test_executor.execute.side_effect = mock_execute
        mock_test_partition_executor.execute.side_effect = mock_execute
        execution_manager_without_executors.register_executor(mock_test_executor)
        execution_manager_without_executors.register_executor(
            mock_test_partition_executor
        )

        # Patch the relevant methods to record execution timings for measurement
        original_handle_global_queue_once = (
            execution_manager_without_executors._handle_global_queue_once
        )
        original_handle_partition_queue_once = (
            execution_manager_without_executors._handle_partition_queue_once
        )

        async def wrapped_handle_global_queue_once() -> None:
            start_time = datetime.now()
            await original_handle_global_queue_once()
            try:
                run_measurements[GLOBAL_SOURCE].append(
                    RunMeasurement(start_time=start_time, end_time=datetime.now())
                )
            except Exception as e:
                logger.error(f"Error recording run measurement: {e}")

        async def wrapped_handle_partition_queue_once(partition_name: str) -> None:
            start_time = datetime.now()
            await original_handle_partition_queue_once(partition_name)
            try:
                run_measurements[partition_name].append(
                    RunMeasurement(start_time=start_time, end_time=datetime.now())
                )
            except Exception as e:
                logger.error(f"Error recording run measurement: {e}")

        setattr(
            execution_manager_without_executors,
            "_handle_global_queue_once",
            wrapped_handle_global_queue_once,
        )
        setattr(
            execution_manager_without_executors,
            "_handle_partition_queue_once",
            wrapped_handle_partition_queue_once,
        )
        mock_port_client.claim_pending_runs.side_effect = lambda limit, visibility_timeout_ms, exclude_action_identifiers=None, exclude_wf_nodes_uid=None: [
            *[
                generate_mock_action_run(
                    action_type=mock_test_partition_executor.ACTION_NAME,
                    integrationActionExecutionProperties={"partition_name": partition1},
                )
                for _ in range(5)
            ],
            *[
                generate_mock_action_run(
                    action_type=mock_test_partition_executor.ACTION_NAME,
                    integrationActionExecutionProperties={"partition_name": partition2},
                )
                for _ in range(5)
            ],
            *[generate_mock_action_run() for _ in range(5)],
        ]

        def check_global_queue_measurements() -> None:
            queue_measurements = run_measurements[GLOBAL_SOURCE]
            assert any(
                m.end_time >= queue_measurements[i + 1].start_time
                for i, m in enumerate(queue_measurements[:-1])
            )

        def check_partition_queue_measurements(queue_name: str) -> None:
            queue_measurements = run_measurements[queue_name]
            for idx, measurement in enumerate(queue_measurements):
                if idx == len(queue_measurements) - 1:
                    continue
                assert measurement.end_time < queue_measurements[idx + 1].start_time

        # Act
        await execution_manager_without_executors.start_processing_action_runs()
        await asyncio.sleep(1)
        await execution_manager_without_executors.shutdown()

        # Assert
        assert execution_manager_without_executors._polling_task is not None
        assert execution_manager_without_executors._polling_task.cancelled()
        assert len(execution_manager_without_executors._workers_pool) == 0
        for queue_name in run_measurements:
            assert len(run_measurements[queue_name]) > 0
            if queue_name == GLOBAL_SOURCE:
                check_global_queue_measurements()
            else:
                check_partition_queue_measurements(queue_name)

    @pytest.mark.asyncio
    async def test_execute_run_handles_general_exception(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
        mock_test_executor: MagicMock,
    ) -> None:
        # Arrange
        run = generate_mock_action_run()
        error_msg = "Test error"
        mock_test_executor.execute.side_effect = Exception(error_msg)

        # Act
        await execution_manager._execute_run(run)

        # Assert
        assert mock_port_client.report_run_completed.call_count == 1
        called_args, called_kwargs = mock_port_client.report_run_completed.call_args
        assert called_args[0] == run
        assert called_kwargs["success"] is False
        assert error_msg in called_kwargs["message"]
        assert called_kwargs.get("should_raise") is False

    @pytest.mark.asyncio
    async def test_execute_run_handles_action_execution_error_without_stack_trace(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
        mock_test_executor: MagicMock,
    ) -> None:
        run = generate_mock_action_run()
        error_msg = (
            "Could not trigger pipeline for project 'x' on ref 'y': Reference not found"
        )
        mock_test_executor.execute.side_effect = ActionExecutionError(error_msg)

        with patch.object(logger, "exception") as mock_exception_log:
            await execution_manager._execute_run(run)

        mock_exception_log.assert_not_called()
        mock_port_client.report_run_completed.assert_called_once_with(
            run,
            success=False,
            message=error_msg,
            status_label=DEFAULT_FAILURE_STATUS_LABEL,
            should_raise=False,
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error",
        [ActionExecutionError("no label on this one"), Exception("unexpected")],
        ids=["action_execution_error", "unexpected_exception"],
    )
    async def test_execute_run_labels_failures_that_supply_no_label(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
        mock_test_executor: MagicMock,
        error: Exception,
    ) -> None:
        """A failure without its own label still gets the generic one.

        A run keeps the last label it was given, so reporting no label here
        would leave an in-progress label such as "Dispatching workflow" on a run
        that has already failed.
        """
        mock_test_executor.execute.side_effect = error

        await execution_manager._execute_run(generate_mock_action_run())

        _, called_kwargs = mock_port_client.report_run_completed.call_args
        assert called_kwargs["status_label"] == DEFAULT_FAILURE_STATUS_LABEL

    @pytest.mark.asyncio
    async def test_execute_run_pauses_the_run_when_the_user_must_authenticate(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
        mock_test_executor: MagicMock,
    ) -> None:
        run = generate_mock_wf_node_run()
        mock_test_executor.execute.side_effect = UserAuthRequiredError()

        await execution_manager._execute_run(run)

        mock_port_client.patch_run.assert_called_once_with(
            run, {"reauthRequired": True}, should_raise=False
        )
        # The run is paused, not finished; reporting completion would fail it.
        mock_port_client.report_run_completed.assert_not_called()

    @pytest.mark.asyncio
    async def test_execute_run_acks_before_pausing_when_rate_limit_check_requires_auth(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        run = generate_mock_wf_node_run()
        executor = execution_manager._actions_executors["test_action"]
        calls = MagicMock()
        calls.attach_mock(mock_port_client.acknowledge_run, "acknowledge_run")
        calls.attach_mock(mock_port_client.patch_run, "patch_run")

        with patch.object(
            executor,
            "is_close_to_rate_limit",
            side_effect=UserAuthRequiredError(),
        ):
            await execution_manager._execute_run(run)

        assert [c[0] for c in calls.mock_calls] == ["acknowledge_run", "patch_run"]
        mock_port_client.patch_run.assert_called_once_with(
            run, {"reauthRequired": True}, should_raise=False
        )
        mock_port_client.report_run_completed.assert_not_called()

    @pytest.mark.asyncio
    async def test_execute_run_fails_when_rate_limit_check_raises_action_error(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        """GitHub resolves the user token during is_close_to_rate_limit (before ack).

        A misconfigured identity exchange must fail the run, not leave it Queued
        while Ocean retries the exchange forever.
        """
        run = generate_mock_wf_node_run()
        executor = execution_manager._actions_executors["test_action"]
        error_msg = "Could not read the user's token: Missing identity OAuth"

        with patch.object(
            executor,
            "is_close_to_rate_limit",
            side_effect=ActionExecutionError(error_msg),
        ):
            await execution_manager._execute_run(run)

        mock_port_client.acknowledge_run.assert_called_once_with(run)
        mock_port_client.report_run_completed.assert_called_once()
        _, kwargs = mock_port_client.report_run_completed.call_args
        assert kwargs["success"] is False
        assert kwargs["message"] == error_msg
        assert kwargs["status_label"] == DEFAULT_FAILURE_STATUS_LABEL
        mock_port_client.patch_run.assert_not_called()

    @pytest.mark.asyncio
    async def test_execute_run_skips_pause_when_another_worker_acked_the_run(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        run = generate_mock_wf_node_run()
        executor = execution_manager._actions_executors["test_action"]
        mock_port_client.acknowledge_run.side_effect = RunAlreadyAcknowledgedError()

        with patch.object(
            executor,
            "is_close_to_rate_limit",
            side_effect=UserAuthRequiredError(),
        ):
            await execution_manager._execute_run(run)

        mock_port_client.patch_run.assert_not_called()
        mock_port_client.report_run_completed.assert_not_called()

    @pytest.mark.asyncio
    async def test_execute_run_handles_acknowledge_run_api_error(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        # Arrange
        run = generate_mock_action_run()
        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"
        http_error = httpx.HTTPStatusError(
            "500 Internal Server Error",
            request=MagicMock(),
            response=mock_response,
        )
        mock_port_client.acknowledge_run.side_effect = http_error

        with patch.object(
            execution_manager._actions_executors["test_action"], "execute"
        ) as mock_execute:
            with pytest.raises(httpx.HTTPStatusError):
                await execution_manager._execute_run(run)

            mock_execute.assert_not_called()

        mock_port_client.report_run_completed.assert_not_called()

    @pytest.mark.asyncio
    async def test_polling_continues_after_api_errors(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        """Verify that polling loop continues running even after multiple API errors"""
        # Arrange
        execution_manager._high_watermark = 10
        execution_manager._poll_check_interval_seconds = 0

        poll_count = 0

        async def claim_runs_with_errors(
            limit: int,
            visibility_timeout_ms: int,
            exclude_action_identifiers: list[str] | None = None,
            exclude_wf_nodes_uid: list[str] | None = None,
        ) -> list[ActionRun]:
            nonlocal poll_count
            poll_count += 1
            # Fail on first and third attempts, succeed on second and fourth
            if poll_count in [1, 3]:
                mock_response = MagicMock(spec=httpx.Response)
                mock_response.status_code = 500
                raise httpx.HTTPStatusError(
                    "500 Internal Server Error",
                    request=MagicMock(),
                    response=mock_response,
                )
            return [generate_mock_action_run()]

        mock_port_client.claim_pending_runs.side_effect = claim_runs_with_errors

        # Act
        polling_task: asyncio.Task[None] = asyncio.create_task(
            execution_manager._poll_action_runs()
        )
        await asyncio.sleep(0.2)
        await execution_manager._gracefully_cancel_task(polling_task)

        # Assert
        # Polling should have continued through errors
        assert poll_count >= 4
        assert mock_port_client.claim_pending_runs.call_count >= 4
        # Should have successfully processed runs from successful polls
        assert await execution_manager._get_queues_size() > 0

    @pytest.mark.asyncio
    async def test_process_actions_runs_handles_exceptions_gracefully(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
        mock_test_executor: MagicMock,
    ) -> None:
        """Verify that _process_actions_runs catches exceptions and doesn't crash the worker"""
        # Arrange
        run = generate_mock_action_run()

        # Make execute raise an exception, and report_run_completed also fail
        mock_test_executor.execute.side_effect = Exception("Execution failed")
        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = 503
        patch_error = httpx.HTTPStatusError(
            "503 Service Unavailable",
            request=MagicMock(),
            response=mock_response,
        )
        mock_port_client.report_run_completed.side_effect = patch_error

        # Add run to queue
        await execution_manager._add_run_to_queue(run, GLOBAL_SOURCE)

        # Act
        # Start worker loop which should handle exceptions gracefully
        worker_task = asyncio.create_task(execution_manager._process_actions_runs())

        # Wait for worker to process the run
        await asyncio.sleep(0.1)

        # Signal shutdown - worker should still be running (not crashed)
        execution_manager._is_shutting_down.set()

        # Wait a bit more to ensure worker handles shutdown
        await asyncio.sleep(0.1)

        # Cancel worker
        worker_task.cancel()
        try:
            await worker_task
        except asyncio.CancelledError:
            pass

        # Assert
        # Exception should have been caught by worker loop, not crashed
        # Run should have been acknowledged before execution failed
        mock_port_client.acknowledge_run.assert_called_once_with(run)
        # report_run_completed should have been attempted (even if it failed)
        mock_port_client.report_run_completed.assert_called_once()
        # Worker task should have completed (either naturally or cancelled), not crashed
        assert worker_task.done()

    @pytest.mark.asyncio
    async def test_poll_action_runs_continues_after_error_handling_runs(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        # Arrange
        execution_manager._high_watermark = 10
        execution_manager._poll_check_interval_seconds = 0

        # First call succeeds, second call fails, third call succeeds again
        call_count = 0

        async def claim_runs_side_effect(
            limit: int,
            visibility_timeout_ms: int,
            exclude_action_identifiers: list[str] | None = None,
            exclude_wf_nodes_uid: list[str] | None = None,
        ) -> list[ActionRun]:
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                mock_response = MagicMock(spec=httpx.Response)
                mock_response.status_code = 500
                mock_response.text = "Internal Server Error"
                raise httpx.HTTPStatusError(
                    "500 Internal Server Error",
                    request=MagicMock(),
                    response=mock_response,
                )
            return [generate_mock_action_run()]

        mock_port_client.claim_pending_runs.side_effect = claim_runs_side_effect

        # Act
        polling_task: asyncio.Task[None] = asyncio.create_task(
            execution_manager._poll_action_runs()
        )
        await asyncio.sleep(0.15)  # Allow multiple poll attempts
        await execution_manager._gracefully_cancel_task(polling_task)

        # Assert
        # Should have attempted to poll multiple times, handling the error gracefully
        assert mock_port_client.claim_pending_runs.call_count >= 2
        # Should have successfully added runs from successful polls
        assert await execution_manager._get_queues_size() > 0

    @pytest.mark.asyncio
    async def test_execute_wf_node_run_should_acknowledge_with_unified_api(
        self,
        execution_manager: ExecutionManager,
        mock_port_client: MagicMock,
    ) -> None:
        """Test that WorkflowNodeRun uses unified API calls."""
        # Arrange
        mock_wf_node_run = generate_mock_wf_node_run()

        # Act
        with patch.object(
            execution_manager._actions_executors["test_action"], "execute"
        ) as mock_execute:
            await execution_manager._execute_run(mock_wf_node_run)

            # Assert - should use unified API
            mock_port_client.acknowledge_run.assert_called_once_with(mock_wf_node_run)
            mock_execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_action_and_wf_node_runs_share_same_queue(
        self,
        execution_manager: ExecutionManager,
    ) -> None:
        """Test that action runs and workflow node runs use the same queue."""
        # Arrange
        action_run = generate_mock_action_run()
        wf_node_run = generate_mock_wf_node_run()

        # Act
        await execution_manager._add_run_to_queue(action_run, GLOBAL_SOURCE)
        await execution_manager._add_run_to_queue(wf_node_run, GLOBAL_SOURCE)

        # Assert - both should be in the same queue
        assert await execution_manager._global_queue.size() == 2
        assert action_run.id in execution_manager._deduplication_set
        assert wf_node_run.id in execution_manager._deduplication_set
