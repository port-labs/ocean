"""Inject Port MCP HTTP server into Cursor ``mcpServers`` (per-run bearer)."""

from __future__ import annotations

from typing import Any

from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.utils import get_run_access_token
from port_ocean.core.models import IntegrationRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

PORT_MCP_SERVER_NAME = "port"

_TOKEN_ERROR = (
    "enablePortMcp requires executionIdentity on the workflow node "
    "(actor or service_account) and a portAccessToken on the claimed run"
)


def merge_port_mcp_into_config(
    config: dict[str, Any],
    run: IntegrationRun,
    *,
    enable_port_mcp: bool,
) -> dict[str, Any]:
    if not enable_port_mcp:
        return config
    if not ocean.config.port.mcp_url:
        raise ActionExecutionError(
            "Port MCP URL is not configured for this integration"
        )

    access_token = get_run_access_token(run)
    if access_token is None:
        raise ActionExecutionError(_TOKEN_ERROR)

    merged = dict(config)
    existing_raw = merged.get("mcpServers")
    user_servers: list[dict[str, Any]] = []
    if existing_raw is not None:
        if not isinstance(existing_raw, list):
            raise ActionExecutionError("config.mcpServers must be an array when set")
        user_servers = [
            item
            for item in existing_raw
            if isinstance(item, dict) and item.get("name") != PORT_MCP_SERVER_NAME
        ]
    merged["mcpServers"] = [
        *user_servers,
        {
            "name": PORT_MCP_SERVER_NAME,
            "type": "http",
            "url": str(ocean.config.port.mcp_url).rstrip("/"),
            "headers": {
                "Authorization": f"Bearer {access_token}",
                "x-read-only-mode": "0",
            },
        },
    ]
    return merged
