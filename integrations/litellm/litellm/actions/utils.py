from typing import Annotated, Any

from pydantic import BeforeValidator, StringConstraints
from pydantic_core import PydanticCustomError

from litellm.helpers.exceptions import LitellmActionError

# A required text input. Surrounding whitespace, which Port templates can
# leave behind, is stripped, and a blank value is rejected before any call.
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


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


def entity_id_or_none(value: object) -> str | None:
    """Read an EntityId input without validating it, for a partition key.

    Partition keys are computed before `execute`, outside the code that reports
    failures, so a missing or invalid value gives None and `execute` reports it.
    """
    if isinstance(value, dict):
        value = value.get("identifier")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def config_object(config: dict[str, Any], key: str) -> dict[str, Any]:
    """Return `config[key]` as an object, or fail the run if it is another type."""
    value = config.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise LitellmActionError(
            f"config.{key} must be an object.", status_label="Invalid inputs"
        )
    return value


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
