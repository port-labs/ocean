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
