"""Push integration definitions to Port when they differ from what Port serves.

Failures are logged only; they do not affect integration startup.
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
from port_ocean.utils.misc import generate_uuid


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
