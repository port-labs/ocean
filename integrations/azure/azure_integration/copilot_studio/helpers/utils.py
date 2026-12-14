from typing import Any

import yaml  # type: ignore[import-untyped]
from loguru import logger


def normalize_environment_url(environment_url: str) -> str:
    """Canonical Dataverse URL: the key for the client cache and the entity `url`."""
    return environment_url.strip().rstrip("/").lower()


def parse_component_data(raw: object) -> dict[str, Any] | None:
    """Parse a botcomponent `data` column (YAML text) into a dict.

    Returns None when the column is empty, is not valid YAML, or is not a mapping,
    so one malformed component never fails the resync.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = yaml.safe_load(raw)
    except yaml.YAMLError as error:
        logger.warning(f"Skipping unparsable Copilot Studio component data: {error}")
        return None
    return parsed if isinstance(parsed, dict) else None
