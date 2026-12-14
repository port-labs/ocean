from typing import Annotated, Any

from pydantic import StringConstraints

from litellm.helpers.exceptions import LitellmActionError

# A required text input. Surrounding whitespace, which Port templates can
# leave behind, is stripped, and a blank value is rejected before any call.
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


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
