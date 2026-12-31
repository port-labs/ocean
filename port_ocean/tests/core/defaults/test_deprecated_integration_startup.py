"""What Ocean does at startup when Port has hard-deprecated the installation.

Port rejects every PATCH on an integration with `deprecated: true`
(422 `integration_deprecated`). Ocean sends a PATCH at startup only when the
stored integration differs from the running one (for example a new `version`).
These tests pin down both sides of that interaction.
"""

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from port_ocean.clients.port.client import PortClient
from port_ocean.config.settings import IntegrationConfiguration
from port_ocean.context.ocean import PortOceanContext
from port_ocean.core.defaults.initialization.initialize import (
    _verify_integration_configuration,
)
from port_ocean.core.models import ProcessingMode
from port_ocean.ocean import Ocean

RUNNING_VERSION = "0.4.84-post1"


def _deprecated_patch_error() -> httpx.HTTPStatusError:
    request = httpx.Request("PATCH", "http://port.test/v1/integration/aws")
    response = httpx.Response(
        422,
        request=request,
        json={
            "ok": False,
            "error": "integration_deprecated",
            "message": (
                "This integration is deprecated and can no longer be updated "
                "or resynced. Migrate to a supported integration."
            ),
        },
    )
    return httpx.HTTPStatusError(
        "422 integration_deprecated", request=request, response=response
    )


@pytest.fixture
def port_client() -> PortClient:
    client = MagicMock(spec=PortClient)
    client.patch_integration = AsyncMock()
    client.integration_version = RUNNING_VERSION
    return client


@pytest.fixture
def integration_config() -> IntegrationConfiguration:
    config = MagicMock(spec=IntegrationConfiguration)
    config.integration = MagicMock()
    config.integration.type = "aws"
    config.integration.incremental_sync_enabled = False
    config.event_listener = MagicMock()
    config.event_listener.get_changelog_destination_details = MagicMock(return_value={})
    config.actions_processor = MagicMock()
    config.actions_processor.enabled = False
    return config


@pytest.fixture(autouse=True)
def patched_ocean(
    monkeypatch: pytest.MonkeyPatch, port_client: PortClient
) -> PortOceanContext:
    ocean_mock = MagicMock(spec=Ocean)
    ocean_mock.port_client = port_client
    context = PortOceanContext(ocean_mock)
    context._app = ocean_mock
    monkeypatch.setattr(
        "port_ocean.core.defaults.initialization.initialize.ocean", context
    )
    return context


def _stored_integration(**overrides: Any) -> dict[str, Any]:
    integration: dict[str, Any] = {
        "installationAppType": "aws",
        "version": RUNNING_VERSION,
        "actionsProcessingEnabled": False,
        "incrementalSyncEnabled": False,
        "changelogDestination": {},
        "processingMode": ProcessingMode.dsp,
        "deprecated": True,
    }
    integration.update(overrides)
    return integration


@pytest.mark.asyncio
async def test_restart_on_same_version_sends_no_patch(
    port_client: PortClient, integration_config: IntegrationConfiguration
) -> None:
    """A deprecated install restarting on the version it already runs is safe."""
    await _verify_integration_configuration(integration_config, _stored_integration())

    port_client.patch_integration.assert_not_awaited()  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_restart_on_newer_version_hits_the_deprecated_guard(
    port_client: PortClient, integration_config: IntegrationConfiguration
) -> None:
    """Running a newer image than the stored version sends a PATCH, and Port
    answers 422 for a deprecated integration. Today Ocean does not swallow it,
    so startup fails. This is the follow-up hard-deprecation gap."""
    port_client.patch_integration.side_effect = _deprecated_patch_error()  # type: ignore[attr-defined]

    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await _verify_integration_configuration(
            integration_config, _stored_integration(version="0.4.83-post1")
        )

    assert exc_info.value.response.status_code == 422
    port_client.patch_integration.assert_awaited_once()  # type: ignore[attr-defined]
