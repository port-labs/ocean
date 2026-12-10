from typing import Any
from collections.abc import Generator
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent
from port_ocean.core.handlers.port_app_config.models import (
    PortResourceConfig,
    EntityMapping,
    MappingsConfig,
)
from integration import LabelResourceConfig, LabelSelector
from webhook_processors.label_webhook_processor import LabelWebhookProcessor
from linear.utils import ObjectKind


@pytest.fixture
def label_processor(mock_webhook_event: WebhookEvent) -> LabelWebhookProcessor:
    return LabelWebhookProcessor(event=mock_webhook_event)


@pytest.fixture
def valid_label_payload() -> dict[str, Any]:
    return {
        "action": "create",
        "type": "IssueLabel",
        "data": {"id": "label-123", "name": "Bug", "color": "#FF0000"},
    }


@pytest.fixture
def invalid_label_payload() -> dict[str, Any]:
    return {
        "type": "IssueLabel",
        "data": {"name": "Bug", "color": "#FF0000"},  # Missing id
    }


@pytest.fixture
def non_label_payload() -> dict[str, Any]:
    return {
        "action": "create",
        "type": "Issue",
        "data": {"identifier": "ABC-123", "title": "Test Issue"},
    }


@pytest.fixture
def mock_resource_config() -> LabelResourceConfig:
    return LabelResourceConfig(
        kind=ObjectKind.LABEL,
        selector=LabelSelector(query="true", includeLabelChildren=False),
        port=PortResourceConfig(
            entity=MappingsConfig(
                mappings=EntityMapping(
                    identifier=".id",
                    title=".name",
                    blueprint='"linearLabel"',
                    properties={},
                )
            )
        ),
    )


@pytest.fixture
def mock_exporter() -> Generator[AsyncMock, None, None]:
    with (
        patch("webhook_processors.label_webhook_processor.LinearClient") as mock_client,
        patch("webhook_processors.label_webhook_processor.LabelExporter") as mock,
    ):
        mock_client.create_from_ocean_configuration.return_value = MagicMock()
        exporter = AsyncMock()
        mock.return_value = exporter
        yield exporter


@pytest.mark.asyncio
class TestLabelWebhookProcessor:
    async def test_should_process_event_valid_event(
        self,
        label_processor: LabelWebhookProcessor,
        valid_label_payload: dict[str, Any],
    ) -> None:
        event = WebhookEvent(
            trace_id="test",
            payload=valid_label_payload,
            headers={"linear-event": "IssueLabel"},
        )
        should_process = await label_processor.should_process_event(event)
        assert should_process is True

    async def test_should_process_event_invalid_event(
        self,
        label_processor: LabelWebhookProcessor,
        valid_label_payload: dict[str, Any],
    ) -> None:
        event = WebhookEvent(trace_id="test", payload=valid_label_payload, headers={})
        should_process = await label_processor.should_process_event(event)
        assert should_process is False

    async def test_should_process_event_non_label_payload(
        self, label_processor: LabelWebhookProcessor, non_label_payload: dict[str, Any]
    ) -> None:

        should_process = await label_processor.validate_payload(non_label_payload)
        assert should_process is False

    async def test_get_matching_kinds(
        self,
        label_processor: LabelWebhookProcessor,
        valid_label_payload: dict[str, Any],
    ) -> None:
        event = WebhookEvent(trace_id="test", payload=valid_label_payload, headers={})
        kinds = await label_processor.get_matching_kinds(event)
        assert kinds == ["label"]

    @pytest.mark.parametrize(
        "action, expected_results",
        [
            ("create", {"updated_count": 1, "deleted_count": 0, "client_called": True}),
            (
                "remove",
                {"updated_count": 0, "deleted_count": 1, "client_called": False},
            ),
        ],
        ids=["add_action", "remove_action"],
    )
    async def test_handle_event_success(
        self,
        mock_exporter: AsyncMock,
        label_processor: LabelWebhookProcessor,
        valid_label_payload: dict[str, Any],
        mock_resource_config: LabelResourceConfig,
        action: str,
        expected_results: dict[str, Any],
    ) -> None:
        # Mock response data
        mock_label_data = {
            "id": "label-123",
            "name": "Bug",
            "color": "#FF0000",
            "description": "Bug label",
        }
        mock_exporter.get_resource.return_value = mock_label_data

        # Modify payload
        valid_label_payload["action"] = action

        # Process the event
        result = await label_processor.handle_event(
            valid_label_payload, mock_resource_config
        )

        # Assert results
        assert len(result.updated_raw_results) == expected_results["updated_count"]
        assert len(result.deleted_raw_results) == expected_results["deleted_count"]

        if expected_results["client_called"]:
            mock_exporter.get_resource.assert_called_once()
            assert (
                mock_exporter.get_resource.call_args.args[0].resource_id == "label-123"
            )
            assert result.updated_raw_results[0] == mock_label_data
        else:
            mock_exporter.get_resource.assert_not_called()
