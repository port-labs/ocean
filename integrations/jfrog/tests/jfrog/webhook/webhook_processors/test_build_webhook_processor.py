from typing import Any
from unittest.mock import AsyncMock, patch

from jfrog.core.exporters.build import SingleBuildOptions
from jfrog.webhook.webhook_processors.build_webhook_processor import (
    BuildWebhookProcessor,
)
from tests.helpers import resource_config, webhook_event

GET_RESOURCE = "jfrog.webhook.webhook_processors.build_webhook_processor.BuildExporter.get_resource"

UPLOADED: dict[str, Any] = {
    "domain": "build",
    "event_type": "uploaded",
    "data": {
        "build_name": "ledger",
        "build_number": "3",
        "build_repo": "payments-build-info",
    },
}


async def test_upload_refetches_the_build_with_the_selector_options() -> None:
    build = {"name": "ledger", "buildRepo": "payments-build-info"}
    with patch(GET_RESOURCE, AsyncMock(return_value=build)) as get_build:
        results = await BuildWebhookProcessor(webhook_event(UPLOADED)).handle_event(
            UPLOADED,
            resource_config("build", {"lookbackDays": 30, "enrichments": ["vcs"]}),
        )
    get_build.assert_awaited_once_with(
        SingleBuildOptions(
            name="ledger",
            build_repo="payments-build-info",
            lookback_days=30,
            enrichments=["vcs"],
        )
    )
    assert results.updated_raw_results == [build]


async def test_build_without_runs_is_deleted() -> None:
    with patch(GET_RESOURCE, AsyncMock(return_value=None)):
        results = await BuildWebhookProcessor(webhook_event(UPLOADED)).handle_event(
            UPLOADED, resource_config("build")
        )
    assert results.deleted_raw_results == [
        {"name": "ledger", "buildRepo": "payments-build-info"}
    ]


async def test_payload_needs_build_name_and_repo() -> None:
    payload = {**UPLOADED, "data": {"build_name": "ledger"}}
    event = webhook_event(payload)
    assert not await BuildWebhookProcessor(event).validate_payload(payload)
    assert await BuildWebhookProcessor(event).validate_payload(UPLOADED)
