"""Push integration definitions to Port when they differ from what Port serves.

Gated by org feature flag ``FACTORY_CUSTOM_EXECUTORS``. Failures are logged only.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from loguru import logger

from port_ocean.clients.port.client import PortClient
from port_ocean.core.integration_definitions.base import DefinitionModel
from port_ocean.core.integration_definitions.manifest import build_manifest
from port_ocean.core.integration_definitions.registry import DEFINITIONS
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.core.models import IntegrationFeatureFlag
from port_ocean.utils.misc import generate_uuid

RUNTIME_DEFINITIONS_FEATURE_FLAG = IntegrationFeatureFlag.FACTORY_CUSTOM_EXECUTORS


def build_definitions(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, DefinitionModel]:
    definitions: dict[str, DefinitionModel] = {}
    for definition in DEFINITIONS.values():
        if (content := definition.build(integration_class, path)) is not None:
            definitions[definition.TYPE] = content
    return definitions


async def sync_definitions(
    port_client: PortClient,
    integration_class: type[BaseIntegration],
    path: Path,
    version: str,
) -> str | None:
    try:
        flags = await port_client.get_organization_feature_flags(
            should_raise=False, should_log=False
        )
        if RUNTIME_DEFINITIONS_FEATURE_FLAG not in flags:
            logger.info(
                f"Skipping integration definitions sync "
                f"({RUNTIME_DEFINITIONS_FEATURE_FLAG} is disabled)"
            )
            return None
    except Exception as error:
        logger.bind(local_only=True).warning(
            f"Could not read organization feature flags, skipping definitions sync: {error!r}"
        )
        return None

    try:
        definitions = build_definitions(integration_class, path)
    except Exception as error:
        logger.warning(f"Not syncing definitions, failed to build them: {error!r}")
        return None
    if "spec" not in definitions:
        logger.warning(
            f"Not syncing definitions, no .port/spec.json in {path.resolve()}"
        )
        return None

    shas = build_manifest(definitions).definitions_sha
    content = {t: d.to_json_dict() for t, d in definitions.items()}
    instance_id = generate_uuid()

    try:
        served = await port_client.get_definitions()
        if served["version"] == version and served["definitionsSha"] == shas:
            logger.info("Synced integration definitions: unchanged")
            return "unchanged"
        result = await port_client.put_definitions(version, instance_id, content)
        logger.info(f"Synced integration definitions: {result}")
        return result
    except httpx.HTTPError as error:
        if isinstance(error, httpx.HTTPStatusError):
            status = error.response.status_code
            if status == httpx.codes.REQUEST_ENTITY_TOO_LARGE:
                size_kb = len(json.dumps(content).encode()) // 1024
                detail = f"the definitions are too large to store ({size_kb} KB)"
            else:
                detail = f"status {status}: {error.response.text[:500]}"
        else:
            detail = repr(error)
        logger.warning(f"Failed to sync integration definitions, {detail}")
        return None
