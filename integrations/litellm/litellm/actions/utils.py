from typing import Annotated, Any, TypeVar

from pydantic import BeforeValidator, StringConstraints, TypeAdapter, ValidationError
from pydantic_core import PydanticCustomError

from litellm.helpers.exceptions import LitellmActionError

T = TypeVar("T")

# A required text input. Surrounding whitespace, which Port templates can
# leave behind, is stripped, and a blank value is rejected before any call.
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        return value.strip() or None
    return value


# An optional text input: stripped, and None when it is left blank.
OptionalStr = Annotated[str | None, BeforeValidator(_blank_to_none)]


def default_when_none(default: Any) -> BeforeValidator:
    """Use `default` when Port sends null for an optional input left empty."""
    return BeforeValidator(lambda value: default if value is None else value)


def _entity_identifier(value: object) -> object:
    """Accept a Port entity where an id is expected, and name a missing value.

    A workflow entity input can pass the whole entity instead of its
    identifier. The LiteLLM mappings use agent_id and server_id as the entity
    identifiers, so the identifier is the id the proxy expects.
    """
    if value is None:
        raise PydanticCustomError(
            "missing_value",
            "no value was sent; check the workflow expression that fills it",
        )
    if isinstance(value, dict) and isinstance(value.get("identifier"), str):
        return value["identifier"]
    return value


# A LiteLLM id given as text or as the Port entity that represents it.
EntityId = Annotated[NonEmptyStr, BeforeValidator(_entity_identifier)]

# Several EntityId inputs; empty when Port sends null.
EntityIdList = Annotated[list[EntityId], default_when_none([])]

_ENTITY_ID: TypeAdapter[str] = TypeAdapter(EntityId)
_NON_EMPTY_STR: TypeAdapter[str] = TypeAdapter(NonEmptyStr)


def _validate_or_none(adapter: TypeAdapter[T], value: object) -> T | None:
    try:
        return adapter.validate_python(value)
    except ValidationError:
        return None


def entity_id_or_none(value: object) -> str | None:
    """Read an EntityId input for a partition key, or None when it is invalid.

    Partition keys are computed before `execute`, outside the code that reports
    failures, so an invalid value gives None and `execute` reports it. The
    input models use the same type, so the two cannot drift apart.
    """
    return _validate_or_none(_ENTITY_ID, value)


def optional_str_or_none(value: object) -> str | None:
    """Read an OptionalStr input for a partition key, or None when it is blank.

    NonEmptyStr strips and rejects a blank value, which is what OptionalStr
    turns into None.
    """
    return _validate_or_none(_NON_EMPTY_STR, value)


def resolve_requested_mcp_servers(
    requested: list[str], lookup: dict[str, str]
) -> list[str]:
    """Return the server_id for each requested MCP server, in request order.

    The proxy stores any string it is given in `object_permission.mcp_servers`,
    including one that matches no server, so the action checks each reference
    against `/v1/mcp/server` first. A reference can be a server_id, alias, or
    server_name, resolved with the proxy's own priority.
    """
    unknown = [reference for reference in requested if reference not in lookup]
    if unknown:
        raise LitellmActionError(
            "These MCP servers do not exist in LiteLLM: "
            f"{', '.join(unknown)}. Use a server id, alias, or name from "
            "/v1/mcp/server.",
            status_label="Unknown server",
        )
    resolved: list[str] = []
    for reference in requested:
        server_id = lookup[reference]
        if server_id not in resolved:
            resolved.append(server_id)
    return resolved
