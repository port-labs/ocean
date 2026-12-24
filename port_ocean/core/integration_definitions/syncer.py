"""Tells Port which definitions the running integration has.

At startup the integration sends the sha of each of its definitions. Port compares
them with the release and asks for the content only when they differ, so an
integration that runs its released code never uploads anything.

A failure never stops the integration: it is logged and the integration keeps running.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
from loguru import logger

from port_ocean.clients.port.client import PortClient
from port_ocean.core.integration_definitions.base import DefinitionModel
from port_ocean.core.integration_definitions.manifest import build_manifest
from port_ocean.core.integration_definitions.registry import DEFINITIONS
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import generate_uuid

MAX_ATTEMPTS = 5
INITIAL_BACKOFF_SECONDS = 2.0


def build_definitions(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, DefinitionModel]:
    """Every definition the integration has. Raises if any of them fails to build."""
    definitions = {}
    for definition in DEFINITIONS.values():
        content = definition.build(integration_class, path)
        if content is not None:
            definitions[definition.TYPE] = content
    return definitions


def _is_retryable(error: httpx.HTTPError) -> bool:
    """Whether to try again, on top of the retries the Port client already does.

    409 means that another sync of the same installation is being written.
    """
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return status >= 500 or status == httpx.codes.CONFLICT
    return isinstance(error, httpx.TransportError)


def _describe(error: httpx.HTTPError, content: dict[str, dict[str, Any]]) -> str:
    if not isinstance(error, httpx.HTTPStatusError):
        return repr(error)
    status = error.response.status_code
    if status == httpx.codes.REQUEST_ENTITY_TOO_LARGE:
        size_kb = len(json.dumps(content).encode("utf-8")) // 1024
        return f"the definitions are too large to store ({size_kb} KB)"
    return f"status {status}: {error.response.text[:500]}"


async def _sync_once(
    port_client: PortClient,
    version: str,
    instance_id: str,
    shas: dict[str, str],
    content: dict[str, dict[str, Any]],
) -> str:
    result = await port_client.sync_definitions(version, instance_id, shas)
    if result == "definitions_required":
        result = await port_client.sync_definitions(version, instance_id, shas, content)
    return result


async def sync_definitions(
    port_client: PortClient,
    integration_class: type[BaseIntegration],
    path: Path,
    version: str,
) -> str | None:
    """Sync once, and return Port's answer or None when the sync did not succeed."""
    try:
        definitions = build_definitions(integration_class, path)
    except Exception as error:
        # A partial set would look like the integration dropped the missing ones.
        logger.warning(f"Not syncing definitions, failed to build them: {error!r}")
        return None
    if "spec" not in definitions:
        logger.warning(
            f"Not syncing definitions, no .port/spec.json in {path.resolve()}"
        )
        return None

    shas = build_manifest(definitions).definitions_sha
    content = {
        definition_type: definition.to_json_dict()
        for definition_type, definition in definitions.items()
    }
    # Identifies this process, so Port can tell apart two that share an installation.
    instance_id = generate_uuid()
    delay = INITIAL_BACKOFF_SECONDS
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            result = await _sync_once(port_client, version, instance_id, shas, content)
            logger.info(f"Synced integration definitions: {result}")
            return result
        except httpx.HTTPError as error:
            if not _is_retryable(error) or attempt == MAX_ATTEMPTS:
                logger.warning(
                    f"Failed to sync integration definitions after {attempt} "
                    f"attempt(s), {_describe(error, content)}"
                )
                return None
        await asyncio.sleep(delay)
        delay *= 2
    return None
