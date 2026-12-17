from typing import Any

import pytest
from unittest.mock import MagicMock, AsyncMock
from port_ocean.core.handlers.webhook.webhook_event import (
    WebhookEvent,
    WebhookEventRawResults,
)
from azure_devops.webhooks.webhook_processors.work_item_webhook_processor import (
    WorkItemWebhookProcessor,
)
from azure_devops.webhooks.events import WorkItemEvents

# Resource shapes from ocean-sandbox WI #512264 service-hook payloads (ids only).
WORK_ITEM_512264_ID = 512264
WORK_ITEM_UPDATE_RECORD_ID = 3
OCEAN_SANDBOX_PROJECT_ID = "09133071-189a-457f-aee5-509b78d0db7f"

OCEAN_SANDBOX_RESOURCE_CONTAINERS = {
    "collection": {
        "id": "3fc468ee-d713-462c-8107-99bf563fc851",
        "baseUrl": "https://dev.azure.com/ocean-sandbox/",
    },
    "account": {
        "id": "488ae311-674a-464c-9365-4747331bb936",
        "baseUrl": "https://dev.azure.com/ocean-sandbox/",
    },
    "project": {
        "id": OCEAN_SANDBOX_PROJECT_ID,
        "baseUrl": "https://dev.azure.com/ocean-sandbox/",
    },
}

# Resource bodies from ocean-sandbox WI #512264 service-hook captures (Dec 2026).
WORK_ITEM_RESOURCE_BY_EVENT: dict[WorkItemEvents, dict[str, Any]] = {
    WorkItemEvents.WORK_ITEM_CREATED: {"id": WORK_ITEM_512264_ID, "rev": 1},
    WorkItemEvents.WORK_ITEM_COMMENTED: {"id": WORK_ITEM_512264_ID, "rev": 2},
    WorkItemEvents.WORK_ITEM_DELETED: {"id": WORK_ITEM_512264_ID, "rev": 4},
    WorkItemEvents.WORK_ITEM_UPDATED: {
        "id": WORK_ITEM_UPDATE_RECORD_ID,
        "workItemId": WORK_ITEM_512264_ID,
        "rev": 3,
        "revision": {"id": WORK_ITEM_512264_ID, "rev": 3},
    },
}


def _ocean_sandbox_webhook_payload(event_type: WorkItemEvents) -> dict[str, Any]:
    return {
        "subscriptionId": "test-subscription",
        "notificationId": 1,
        "id": "test-notification-id",
        "eventType": event_type,
        "publisherId": "tfs",
        "resource": WORK_ITEM_RESOURCE_BY_EVENT[event_type],
        "resourceVersion": "1.0",
        "resourceContainers": OCEAN_SANDBOX_RESOURCE_CONTAINERS,
        "createdDate": "2026-12-14T15:30:08.9729781Z",
    }


def _patch_ocean_sandbox_client(
    monkeypatch: pytest.MonkeyPatch, mock_client: MagicMock
) -> None:
    mock_client._organization_base_url = "https://dev.azure.com/ocean-sandbox"
    _mgr = MagicMock()
    _mgr.get_client_for_org.return_value = mock_client
    _mgr.get_clients.return_value = [mock_client]
    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )


@pytest.fixture
def work_item_processor(
    event: WebhookEvent, monkeypatch: pytest.MonkeyPatch
) -> WorkItemWebhookProcessor:
    mock_client = MagicMock()
    mock_client.get_work_item = AsyncMock()
    mock_client.get_single_project = AsyncMock(
        return_value={"id": "project-123", "name": "Test Project"}
    )
    mock_client.filter_projects_by_excluded_tags = AsyncMock(
        return_value=[{"id": "project-123", "name": "Test Project"}]
    )
    mock_client.excluded_tags = None
    _mgr = MagicMock()

    _mgr.get_client_for_org.return_value = mock_client
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )
    return WorkItemWebhookProcessor(event)


@pytest.mark.asyncio
async def test_work_item_should_process_event_created(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    event = WebhookEvent(
        trace_id="test-trace-id",
        payload={
            "eventType": WorkItemEvents.WORK_ITEM_CREATED,
            "publisherId": "tfs",
            "resource": {"id": 123, "project": {"id": "project-123"}},
        },
        headers={},
    )
    assert await work_item_processor.should_process_event(event) is True


@pytest.mark.asyncio
async def test_work_item_should_process_event_updated(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    event = WebhookEvent(
        trace_id="test-trace-id",
        payload={
            "eventType": WorkItemEvents.WORK_ITEM_UPDATED,
            "publisherId": "tfs",
            "resource": {"id": 123, "project": {"id": "project-123"}},
        },
        headers={},
    )
    assert await work_item_processor.should_process_event(event) is True


@pytest.mark.asyncio
async def test_work_item_should_process_event_commented(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    event = WebhookEvent(
        trace_id="test-trace-id",
        payload={
            "eventType": WorkItemEvents.WORK_ITEM_COMMENTED,
            "publisherId": "tfs",
            "resource": {"id": 123, "project": {"id": "project-123"}},
        },
        headers={},
    )
    assert await work_item_processor.should_process_event(event) is True


@pytest.mark.asyncio
async def test_work_item_should_process_event_deleted(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    event = WebhookEvent(
        trace_id="test-trace-id",
        payload={
            "eventType": WorkItemEvents.WORK_ITEM_DELETED,
            "publisherId": "tfs",
            "resource": {"id": 123, "project": {"id": "project-123"}},
        },
        headers={},
    )
    assert await work_item_processor.should_process_event(event) is True


@pytest.mark.asyncio
async def test_work_item_should_process_event_invalid(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    event = WebhookEvent(
        trace_id="test-trace-id",
        payload={
            "eventType": "wrong.event",
            "publisherId": "tfs",
            "resource": {"id": 123},
        },
        headers={},
    )
    assert await work_item_processor.should_process_event(event) is False


@pytest.mark.asyncio
async def test_work_item_get_matching_kinds(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    event = WebhookEvent(trace_id="test-trace-id", payload={}, headers={})
    kinds = await work_item_processor.get_matching_kinds(event)
    assert kinds == ["work-item"]


@pytest.mark.asyncio
async def test_work_item_validate_payload_valid(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    valid_payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"id": 123},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-123", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    assert await work_item_processor.validate_payload(valid_payload) is True


@pytest.mark.asyncio
async def test_work_item_validate_payload_missing_id(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    invalid_payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"project": {"id": "project-123"}},
    }
    assert await work_item_processor.validate_payload(invalid_payload) is False


@pytest.mark.asyncio
async def test_work_item_validate_payload_missing_fields(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    invalid_payload = {"missing": "fields"}
    assert await work_item_processor.validate_payload(invalid_payload) is False


@pytest.mark.asyncio
async def test_work_item_handle_event_created(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_client = MagicMock()
    mock_client.get_work_item = AsyncMock(
        return_value={
            "id": 123,
            "fields": {"System.Title": "Test Work Item"},
            "url": "https://dev.azure.com/test/workitem/123",
        }
    )
    mock_client.get_single_project = AsyncMock(
        return_value={"id": "project-123", "name": "Test Project"}
    )
    mock_client.excluded_tags = None
    _mgr = MagicMock()

    _mgr.get_client_for_org.return_value = mock_client
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"id": 123},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-123", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert len(result.updated_raw_results) == 1
    assert result.updated_raw_results[0]["id"] == 123
    assert result.updated_raw_results[0]["__projectId"] == "project-123"
    assert result.updated_raw_results[0]["__project"] == {
        "id": "project-123",
        "name": "Test Project",
    }
    assert len(result.deleted_raw_results) == 0
    mock_client.get_work_item.assert_called_once_with("project-123", 123)
    mock_client.get_single_project.assert_called_once_with("project-123")


@pytest.mark.asyncio
async def test_work_item_handle_event_updated_uses_work_item_id_not_update_record_id(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADO workitem.updated payloads use resource.id for the update id, not the WI id."""
    mock_client = MagicMock()
    mock_client.get_work_item = AsyncMock(
        return_value={
            "id": 11,
            "fields": {"System.Title": "Live repro 1797250317 - Hello"},
        }
    )
    mock_client.get_single_project = AsyncMock(
        return_value={
            "id": "09133071-189a-457f-aee5-509b78d0db7f",
            "name": "syncer-seed-project-1",
        }
    )
    mock_client.excluded_tags = None
    _mgr = MagicMock()
    _mgr.get_client_for_org.return_value = mock_client
    mock_client._organization_base_url = "https://dev.azure.com/ocean-sandbox"
    _mgr.get_clients.return_value = [mock_client]
    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_UPDATED,
        "publisherId": "tfs",
        "resource": {
            "id": 5,
            "workItemId": 11,
            "revision": {"id": 11, "rev": 4, "fields": {"System.Title": "Live repro"}},
        },
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/ocean-sandbox/"},
            "project": {
                "id": "09133071-189a-457f-aee5-509b78d0db7f",
                "baseUrl": "https://dev.azure.com/ocean-sandbox/",
            },
        },
    }
    result = await work_item_processor.handle_event(payload, MagicMock())
    assert len(result.updated_raw_results) == 1
    assert result.updated_raw_results[0]["id"] == 11
    mock_client.get_work_item.assert_called_once_with(
        "09133071-189a-457f-aee5-509b78d0db7f", 11
    )


@pytest.mark.asyncio
async def test_work_item_handle_event_updated(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_client = MagicMock()
    mock_client.get_work_item = AsyncMock(
        return_value={
            "id": 456,
            "fields": {"System.Title": "Updated Work Item"},
            "url": "https://dev.azure.com/test/workitem/456",
        }
    )
    mock_client.get_single_project = AsyncMock(
        return_value={"id": "project-456", "name": "Test Project"}
    )
    mock_client.excluded_tags = None
    _mgr = MagicMock()

    _mgr.get_client_for_org.return_value = mock_client
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_UPDATED,
        "publisherId": "tfs",
        "resource": {"id": 99, "workItemId": 456},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-456", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert len(result.updated_raw_results) == 1
    assert result.updated_raw_results[0]["id"] == 456
    assert result.updated_raw_results[0]["__projectId"] == "project-456"
    assert result.updated_raw_results[0]["__project"] == {
        "id": "project-456",
        "name": "Test Project",
    }
    assert len(result.deleted_raw_results) == 0
    mock_client.get_work_item.assert_called_once_with("project-456", 456)


@pytest.mark.asyncio
async def test_work_item_handle_event_commented(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_client = MagicMock()
    mock_client.get_work_item = AsyncMock(
        return_value={
            "id": 789,
            "fields": {"System.Title": "Commented Work Item"},
            "url": "https://dev.azure.com/test/workitem/789",
        }
    )
    mock_client.get_single_project = AsyncMock(
        return_value={"id": "project-789", "name": "Test Project"}
    )
    mock_client.excluded_tags = None
    _mgr = MagicMock()

    _mgr.get_client_for_org.return_value = mock_client
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_COMMENTED,
        "publisherId": "tfs",
        "resource": {"id": 789},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-789", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert len(result.updated_raw_results) == 1
    assert result.updated_raw_results[0]["id"] == 789
    assert len(result.deleted_raw_results) == 0


@pytest.mark.asyncio
async def test_work_item_handle_event_deleted(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_client = MagicMock()
    mock_client.get_single_project = AsyncMock(
        return_value={"id": "project-999", "name": "Test Project"}
    )
    mock_client.excluded_tags = None
    _mgr = MagicMock()

    _mgr.get_client_for_org.return_value = mock_client
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )
    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_DELETED,
        "publisherId": "tfs",
        "resource": {"id": 999},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-999", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert len(result.updated_raw_results) == 0
    assert len(result.deleted_raw_results) == 1
    assert result.deleted_raw_results[0]["id"] == 999
    assert "__projectId" not in result.deleted_raw_results[0]
    assert "__project" not in result.deleted_raw_results[0]


@pytest.mark.asyncio
async def test_work_item_validate_payload_missing_work_item_id(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-123", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    assert await work_item_processor.validate_payload(payload) is False


@pytest.mark.asyncio
async def test_work_item_validate_payload_updated_missing_work_item_id(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_UPDATED,
        "publisherId": "tfs",
        "resource": {"id": 3},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-123", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    assert await work_item_processor.validate_payload(payload) is False


@pytest.mark.asyncio
async def test_work_item_validate_ocean_sandbox_512264_payloads(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    for event_type in WORK_ITEM_RESOURCE_BY_EVENT:
        payload = _ocean_sandbox_webhook_payload(event_type)
        assert await work_item_processor.validate_payload(payload) is True


@pytest.mark.asyncio
async def test_work_item_validate_payload_missing_project_id(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"id": 123},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": None},
        },
    }
    assert await work_item_processor.validate_payload(payload) is False


@pytest.mark.asyncio
async def test_work_item_validate_payload_missing_resource_containers(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"id": 123},
    }
    assert await work_item_processor.validate_payload(payload) is False


@pytest.mark.asyncio
async def test_work_item_validate_payload_missing_project_in_containers(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
) -> None:
    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"id": 123},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
        },
    }
    assert await work_item_processor.validate_payload(payload) is False


@pytest.mark.asyncio
async def test_work_item_handle_event_not_found(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_client = MagicMock()
    mock_client.get_work_item = AsyncMock(return_value=None)
    mock_client.get_single_project = AsyncMock(
        return_value={"id": "project-404", "name": "Test Project"}
    )
    mock_client.excluded_tags = None
    _mgr = MagicMock()

    _mgr.get_client_for_org.return_value = mock_client
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_UPDATED,
        "publisherId": "tfs",
        "resource": {"id": 1, "workItemId": 404},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-404", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert len(result.updated_raw_results) == 0
    assert len(result.deleted_raw_results) == 0
    mock_client.get_work_item.assert_called_once_with("project-404", 404)


@pytest.mark.asyncio
async def test_work_item_handle_event_skipped_when_project_matches_excluded_tags(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = {"id": "project-restricted", "name": "Restricted Project"}
    mock_client = MagicMock()
    mock_client.get_single_project = AsyncMock(return_value=project)
    mock_client.filter_projects_by_excluded_tags = AsyncMock(return_value=[])
    mock_client.excluded_tags = ["tr:restricted"]
    _mgr = MagicMock()
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"id": 1},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {
                "id": "project-restricted",
                "baseUrl": "https://dev.azure.com/test/",
            },
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert result.updated_raw_results == []
    assert result.deleted_raw_results == []
    mock_client.filter_projects_by_excluded_tags.assert_called_once_with(
        [{"id": "project-restricted"}], ["tr:restricted"]
    )
    mock_client.get_single_project.assert_not_called()
    mock_client.get_work_item.assert_not_called()


@pytest.mark.asyncio
async def test_work_item_handle_event_allowed_when_project_does_not_match_excluded_tags(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = {"id": "project-allowed", "name": "Allowed Project"}
    work_item = {"id": 2, "fields": {"System.Title": "My Task"}}
    mock_client = MagicMock()
    mock_client.get_single_project = AsyncMock(return_value=project)
    mock_client.filter_projects_by_excluded_tags = AsyncMock(return_value=[project])
    mock_client.get_work_item = AsyncMock(return_value=work_item)
    mock_client.excluded_tags = ["tr:restricted"]
    _mgr = MagicMock()
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_UPDATED,
        "publisherId": "tfs",
        "resource": {"id": 17, "workItemId": 2},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {
                "id": "project-allowed",
                "baseUrl": "https://dev.azure.com/test/",
            },
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert len(result.updated_raw_results) == 1
    assert result.updated_raw_results[0]["id"] == 2
    assert result.updated_raw_results[0]["__project"] == project
    mock_client.filter_projects_by_excluded_tags.assert_called_once_with(
        [{"id": "project-allowed"}], ["tr:restricted"]
    )


@pytest.mark.asyncio
async def test_work_item_handle_event_skips_tag_check_when_no_exclude_filter_configured(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = {"id": "project-123", "name": "Test Project"}
    work_item = {"id": 3, "fields": {"System.Title": "Task"}}
    mock_client = MagicMock()
    mock_client.get_single_project = AsyncMock(return_value=project)
    mock_client.filter_projects_by_excluded_tags = AsyncMock()
    mock_client.get_work_item = AsyncMock(return_value=work_item)
    mock_client.excluded_tags = None
    _mgr = MagicMock()
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"id": 3},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-123", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert len(result.updated_raw_results) == 1
    assert result.updated_raw_results[0]["id"] == 3
    mock_client.filter_projects_by_excluded_tags.assert_not_called()


@pytest.mark.asyncio
async def test_work_item_handle_event_exception(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_client = MagicMock()
    mock_client.get_work_item = AsyncMock(side_effect=Exception("API Error"))
    mock_client.get_single_project = AsyncMock(
        return_value={"id": "project-500", "name": "Test Project"}
    )
    mock_client.excluded_tags = None
    _mgr = MagicMock()

    _mgr.get_client_for_org.return_value = mock_client
    mock_client._organization_base_url = "https://dev.azure.com/test"
    _mgr.get_clients.return_value = [mock_client]

    monkeypatch.setattr(
        "azure_devops.webhooks.webhook_processors.base_processor.AzureDevopsClientManager.create_from_ocean_config",
        lambda: _mgr,
    )

    payload = {
        "eventType": WorkItemEvents.WORK_ITEM_CREATED,
        "publisherId": "tfs",
        "resource": {"id": 500},
        "resourceContainers": {
            "account": {"baseUrl": "https://dev.azure.com/test/"},
            "project": {"id": "project-500", "baseUrl": "https://dev.azure.com/test/"},
        },
    }
    resource_config = MagicMock()

    result = await work_item_processor.handle_event(payload, resource_config)

    assert isinstance(result, WebhookEventRawResults)
    assert len(result.updated_raw_results) == 0
    assert len(result.deleted_raw_results) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event_type",
    [
        WorkItemEvents.WORK_ITEM_CREATED,
        WorkItemEvents.WORK_ITEM_COMMENTED,
        WorkItemEvents.WORK_ITEM_UPDATED,
    ],
)
async def test_work_item_handle_ocean_sandbox_512264_upsert_events(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
    event_type: WorkItemEvents,
) -> None:
    mock_client = MagicMock()
    mock_client.excluded_tags = None
    mock_client.get_single_project = AsyncMock(
        return_value={
            "id": OCEAN_SANDBOX_PROJECT_ID,
            "name": "syncer-seed-project-1",
        }
    )
    mock_client.get_work_item = AsyncMock(
        return_value={"id": WORK_ITEM_512264_ID, "fields": {"System.Title": "Check"}}
    )
    _patch_ocean_sandbox_client(monkeypatch, mock_client)

    payload = _ocean_sandbox_webhook_payload(event_type)
    result = await work_item_processor.handle_event(payload, MagicMock())

    assert len(result.updated_raw_results) == 1
    assert result.updated_raw_results[0]["id"] == WORK_ITEM_512264_ID
    mock_client.get_work_item.assert_called_once_with(
        OCEAN_SANDBOX_PROJECT_ID, WORK_ITEM_512264_ID
    )
    if event_type == WorkItemEvents.WORK_ITEM_UPDATED:
        assert payload["resource"]["id"] == WORK_ITEM_UPDATE_RECORD_ID
        assert payload["resource"]["id"] != WORK_ITEM_512264_ID


@pytest.mark.asyncio
async def test_work_item_handle_ocean_sandbox_512264_deleted(
    work_item_processor: WorkItemWebhookProcessor,
    mock_event_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_client = MagicMock()
    mock_client.excluded_tags = None
    mock_client.get_single_project = AsyncMock(
        return_value={
            "id": OCEAN_SANDBOX_PROJECT_ID,
            "name": "syncer-seed-project-1",
        }
    )
    mock_client.get_work_item = AsyncMock()
    _patch_ocean_sandbox_client(monkeypatch, mock_client)

    payload = _ocean_sandbox_webhook_payload(WorkItemEvents.WORK_ITEM_DELETED)
    result = await work_item_processor.handle_event(payload, MagicMock())

    assert result.updated_raw_results == []
    assert len(result.deleted_raw_results) == 1
    assert result.deleted_raw_results[0]["id"] == WORK_ITEM_512264_ID
    mock_client.get_work_item.assert_not_called()
