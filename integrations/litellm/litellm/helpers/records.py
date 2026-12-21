import hashlib
import re

from loguru import logger
from pydantic import BaseModel, ValidationError

from port_ocean.core.ocean_types import RAW_ITEM


def has_identifier(item: RAW_ITEM, model: type[BaseModel], endpoint: str) -> bool:
    """Return whether ``item`` carries the identifier ``model`` requires.

    A record without one cannot become a Port entity, so it is skipped with a
    warning instead of failing the sync. Other fields are not type-checked here:
    the mapping reads the raw item, and Port rejects a bad property per entity.
    The record itself is not logged because it can carry secrets.
    """
    try:
        model.model_validate(item)
    except ValidationError:
        field = next(iter(model.model_fields))
        logger.warning(
            "Skipping a LiteLLM record from {} that has no {}", endpoint, field
        )
        return False
    return True


# https://docs.port.io/api-reference/create-an-entity/
_MAX_IDENTIFIER_LENGTH = 1000
_IDENTIFIER_UNSAFE = re.compile(r"[^A-Za-z0-9@_.+:/=-]")
_HASH_SUFFIX = re.compile(r"-[0-9a-f]{16}$")


def daily_identifier(date: str, name: str) -> str:
    """Return a Port identifier for one day of a named LiteLLM bucket.

    Model group names and the agent ids callers send are free-form, so
    characters Port rejects become `-` and long names are cut to Port's limit.
    Two names can then look alike (`gpt 4` and `gpt-4`), so a hash of the
    original name is appended whenever the name changed. A name that already
    ends like such a hash gets one too, so it cannot match an escaped name.
    """
    prefix = f"{date}@"
    available = _MAX_IDENTIFIER_LENGTH - len(prefix)
    safe = _IDENTIFIER_UNSAFE.sub("-", name)
    if safe != name or len(safe) > available or _HASH_SUFFIX.search(safe):
        suffix = "-" + hashlib.sha256(name.encode()).hexdigest()[:16]
        safe = safe[: available - len(suffix)] + suffix
    return prefix + safe
