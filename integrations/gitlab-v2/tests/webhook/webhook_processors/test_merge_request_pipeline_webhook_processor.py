import asyncio
from datetime import UTC, datetime
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, call

import httpx
import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from gitlab.helpers.utils import ObjectKind
from gitlab.webhook.webhook_processors import merge_request_pipeline_webhook_processor
from gitlab.webhook.webhook_processors.merge_request_pipeline_webhook_processor import (
    MergeRequestPipelineWebhookProcessor,
)


def _resource_config(
    *,
    states: list[str] | None = None,
    enrich_with_head_checks: bool = True,
) -> MagicMock:
    config = MagicMock()
    config.selector.states = states or ["opened"]
    config.selector.updated_after_datetime = datetime(2022, 1, 1, tzinfo=UTC)
    config.selector.enrich_with_head_checks = enrich_with_head_checks
    return config


def _pipeline_payload(
    *,
    merge_request: dict[str, Any] | None = None,
    ref: str = "feature",
    tag: bool = False,
) -> dict[str, Any]:
    return {
        "object_kind": "pipeline",
        "object_attributes": {
            "id": 31,
            "ref": ref,
            "tag": tag,
            "sha": "bcbb5ec396a2c0f828686f14fac9b80b780504f2",
            "status": "failed",
        },
        "merge_request": merge_request,
        "project": {"id": 1, "path_with_namespace": "group/project"},
    }


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    try:
        mock_app = MagicMock()
        mock_app.config.integration.config = {
            "gitlab_host": "https://gitlab.example.com",
            "gitlab_token": "test-token",
        }
        mock_app.cache_provider = AsyncMock()
        mock_app.cache_provider.get.return_value = None
        initialize_port_ocean_context(mock_app)
    except PortOceanContextAlreadyInitializedError:
        pass


@pytest.fixture
def mock_event() -> WebhookEvent:
    return WebhookEvent(
        trace_id="test-trace-id",
        headers={"x-gitlab-event": "Pipeline Hook"},
        payload={},
    )


@pytest.fixture
def processor(mock_event: WebhookEvent) -> MergeRequestPipelineWebhookProcessor:
    processor = MergeRequestPipelineWebhookProcessor(event=mock_event)
    processor._gitlab_webhook_client = MagicMock()
    processor._gitlab_webhook_client.get_merge_request = AsyncMock()
    processor._gitlab_webhook_client.get_open_merge_requests_for_source_branch = (
        AsyncMock(return_value=[])
    )
    return processor


@pytest.fixture
def client(processor: MergeRequestPipelineWebhookProcessor) -> MagicMock:
    return cast(MagicMock, processor._gitlab_webhook_client)


@pytest.mark.asyncio
class TestMergeRequestPipelineWebhookProcessor:
    async def test_get_matching_kinds(
        self,
        processor: MergeRequestPipelineWebhookProcessor,
        mock_event: WebhookEvent,
    ) -> None:
        assert await processor.get_matching_kinds(mock_event) == [
            ObjectKind.MERGE_REQUEST
        ]

    async def test_should_process_pipeline_hook(
        self, processor: MergeRequestPipelineWebhookProcessor
    ) -> None:
        event = WebhookEvent(
            trace_id="t",
            headers={"x-gitlab-event": "Pipeline Hook"},
            payload=_pipeline_payload(),
        )
        assert await processor.should_process_event(event) is True

    async def test_should_not_process_other_hooks(
        self, processor: MergeRequestPipelineWebhookProcessor
    ) -> None:
        event = WebhookEvent(
            trace_id="t",
            headers={"x-gitlab-event": "Job Hook"},
            payload={"object_kind": "build", "project": {"id": 1}},
        )
        assert await processor.should_process_event(event) is False

    @pytest.mark.parametrize(
        "payload,expected",
        [
            (_pipeline_payload(), True),
            ({"object_kind": "pipeline", "project": {"id": 1}}, False),
            ({"object_kind": "pipeline", "object_attributes": {"id": 1}}, False),
        ],
    )
    async def test_validate_payload(
        self,
        processor: MergeRequestPipelineWebhookProcessor,
        payload: dict[str, Any],
        expected: bool,
    ) -> None:
        assert await processor.validate_payload(payload) is expected

    async def test_skips_when_head_checks_disabled(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        result = await processor.handle_event(
            _pipeline_payload(merge_request={"id": 99, "iid": 7, "state": "opened"}),
            _resource_config(enrich_with_head_checks=False),
        )

        assert result.updated_raw_results == []
        assert result.deleted_raw_results == []
        client.get_merge_request.assert_not_called()
        client.get_open_merge_requests_for_source_branch.assert_not_called()

    async def test_refreshes_merge_request_from_payload(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        enriched = {
            "id": 99,
            "iid": 7,
            "__checksSummary": {"checks_status": "failure"},
        }
        client.get_merge_request.return_value = enriched
        config = _resource_config()

        result = await processor.handle_event(
            _pipeline_payload(
                merge_request={
                    "id": 99,
                    "iid": 7,
                    "state": "opened",
                    "source_project_id": 1,
                    "target_project_id": 1,
                }
            ),
            config,
        )

        assert result.updated_raw_results == [enriched]
        assert result.deleted_raw_results == []
        client.get_merge_request.assert_awaited_once_with(
            1, 7, selector=config.selector
        )
        client.get_open_merge_requests_for_source_branch.assert_not_called()

    async def test_fork_merge_request_uses_target_project(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        client.get_merge_request.return_value = {"id": 99}
        config = _resource_config()

        await processor.handle_event(
            _pipeline_payload(
                merge_request={
                    "id": 99,
                    "iid": 7,
                    "state": "opened",
                    "source_project_id": 1,
                    "target_project_id": 2,
                }
            ),
            config,
        )

        client.get_merge_request.assert_awaited_once_with(
            2, 7, selector=config.selector
        )

    @pytest.mark.parametrize("state", ["merged", "closed"])
    async def test_skips_merge_request_that_is_not_open(
        self,
        processor: MergeRequestPipelineWebhookProcessor,
        client: MagicMock,
        state: str,
    ) -> None:
        result = await processor.handle_event(
            _pipeline_payload(merge_request={"id": 99, "iid": 7, "state": state}),
            _resource_config(states=["opened", "merged", "closed"]),
        )

        assert result.updated_raw_results == []
        assert result.deleted_raw_results == []
        client.get_merge_request.assert_not_called()
        client.get_open_merge_requests_for_source_branch.assert_not_called()

    async def test_deletes_open_merge_request_outside_configured_states(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        merge_request = {"id": 99, "iid": 7, "state": "opened"}

        result = await processor.handle_event(
            _pipeline_payload(merge_request=merge_request),
            _resource_config(states=["merged"]),
        )

        assert result.updated_raw_results == []
        assert result.deleted_raw_results == [merge_request]
        client.get_merge_request.assert_not_called()

    async def test_branch_pipeline_keeps_refreshes_when_one_merge_request_fails(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        client.get_open_merge_requests_for_source_branch.return_value = [
            {
                "id": 99,
                "iid": 7,
                "state": "opened",
                "updated_at": "2026-12-01T00:00:00Z",
            },
            {
                "id": 100,
                "iid": 8,
                "state": "opened",
                "updated_at": "2026-12-01T00:00:00Z",
            },
        ]
        client.get_merge_request.side_effect = [
            httpx.HTTPStatusError(
                "server error",
                request=httpx.Request("GET", "https://gitlab.example.com"),
                response=httpx.Response(502),
            ),
            {"id": 100},
        ]

        result = await processor.handle_event(
            _pipeline_payload(ref="feature"), _resource_config()
        )

        assert result.updated_raw_results == [{"id": 100}]
        assert client.get_merge_request.await_count == 2

    async def test_raises_when_every_merge_request_refresh_fails(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        client.get_merge_request.side_effect = httpx.ConnectError("unreachable")

        with pytest.raises(httpx.ConnectError):
            await processor.handle_event(
                _pipeline_payload(
                    merge_request={"id": 99, "iid": 7, "state": "opened"}
                ),
                _resource_config(),
            )

    async def test_branch_pipeline_refreshes_open_merge_requests_of_branch(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        client.get_open_merge_requests_for_source_branch.return_value = [
            {
                "id": 99,
                "iid": 7,
                "state": "opened",
                "updated_at": "2026-12-01T00:00:00Z",
            },
            {
                "id": 100,
                "iid": 8,
                "state": "opened",
                "updated_at": "2026-12-01T00:00:00Z",
            },
        ]
        client.get_merge_request.side_effect = [{"id": 99}, {"id": 100}]
        config = _resource_config()

        result = await processor.handle_event(_pipeline_payload(ref="feature"), config)

        assert result.updated_raw_results == [{"id": 99}, {"id": 100}]
        assert result.deleted_raw_results == []
        client.get_open_merge_requests_for_source_branch.assert_awaited_once_with(
            1, "feature"
        )
        assert client.get_merge_request.await_args_list == [
            call(1, 7, selector=config.selector),
            call(1, 8, selector=config.selector),
        ]

    async def test_branch_pipeline_without_merge_requests(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        result = await processor.handle_event(
            _pipeline_payload(ref="main"), _resource_config()
        )

        assert result.updated_raw_results == []
        assert result.deleted_raw_results == []
        client.get_merge_request.assert_not_called()

    async def test_tag_pipeline_is_skipped(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        result = await processor.handle_event(
            _pipeline_payload(ref="v1.0.0", tag=True), _resource_config()
        )

        assert result.updated_raw_results == []
        assert result.deleted_raw_results == []
        client.get_open_merge_requests_for_source_branch.assert_not_called()
        client.get_merge_request.assert_not_called()

    async def test_missing_merge_request_is_not_upserted(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        client.get_merge_request.return_value = {}

        result = await processor.handle_event(
            _pipeline_payload(merge_request={"id": 99, "iid": 7, "state": "opened"}),
            _resource_config(),
        )

        assert result.updated_raw_results == []
        assert result.deleted_raw_results == []


def _open_merge_requests(count: int) -> list[dict[str, Any]]:
    return [
        {
            "id": 100 + iid,
            "iid": iid,
            "state": "opened",
            "updated_at": "2026-12-01T00:00:00Z",
        }
        for iid in range(1, count + 1)
    ]


@pytest.mark.asyncio
class TestMergeRequestPipelineRefreshConcurrency:
    async def test_branch_merge_requests_refresh_concurrently(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        client.get_open_merge_requests_for_source_branch.return_value = (
            _open_merge_requests(2)
        )
        both_started = asyncio.Event()
        started: list[int] = []

        async def get_merge_request(
            project_id: int, iid: int, **_: Any
        ) -> dict[str, Any]:
            started.append(iid)
            if len(started) == 2:
                both_started.set()
            # Deadlocks (and times out) if the refreshes run one after another.
            await asyncio.wait_for(both_started.wait(), timeout=1)
            return {"id": 100 + iid}

        client.get_merge_request.side_effect = get_merge_request

        result = await processor.handle_event(
            _pipeline_payload(ref="feature"), _resource_config()
        )

        assert result.updated_raw_results == [{"id": 101}, {"id": 102}]

    async def test_concurrent_refreshes_are_bounded(
        self,
        processor: MergeRequestPipelineWebhookProcessor,
        client: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            merge_request_pipeline_webhook_processor,
            "_MAX_CONCURRENT_MERGE_REQUEST_REFRESHES",
            2,
        )
        client.get_open_merge_requests_for_source_branch.return_value = (
            _open_merge_requests(5)
        )
        in_flight = 0
        peak = 0

        async def get_merge_request(
            project_id: int, iid: int, **_: Any
        ) -> dict[str, Any]:
            nonlocal in_flight, peak
            in_flight += 1
            peak = max(peak, in_flight)
            await asyncio.sleep(0.01)
            in_flight -= 1
            return {"id": 100 + iid}

        client.get_merge_request.side_effect = get_merge_request

        result = await processor.handle_event(
            _pipeline_payload(ref="feature"), _resource_config()
        )

        assert len(result.updated_raw_results) == 5
        assert peak == 2

    async def test_non_http_error_propagates(
        self, processor: MergeRequestPipelineWebhookProcessor, client: MagicMock
    ) -> None:
        client.get_open_merge_requests_for_source_branch.return_value = (
            _open_merge_requests(2)
        )
        client.get_merge_request.side_effect = [KeyError("iid"), {"id": 102}]

        with pytest.raises(KeyError):
            await processor.handle_event(
                _pipeline_payload(ref="feature"), _resource_config()
            )
