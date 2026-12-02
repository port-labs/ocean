from unittest.mock import MagicMock, patch

import pytest
from port_ocean.exceptions.execution_manager import ActionExecutionError

from cursor_cloud_agents.actions.port_mcp_utils import (
    PORT_MCP_SERVER_NAME,
    merge_port_mcp_into_config,
)


def test_merge_port_mcp_into_config_requires_mcp_url() -> None:
    # Arrange
    run = MagicMock()
    mock_ocean = MagicMock()
    mock_ocean.config.port.mcp_url = None

    # Act / Assert
    with (
        patch("cursor_cloud_agents.actions.port_mcp_utils.ocean", mock_ocean),
        pytest.raises(ActionExecutionError, match="Port MCP URL is not configured"),
    ):
        merge_port_mcp_into_config({}, run, enable_port_mcp=True)


def test_merge_port_mcp_into_config_requires_token() -> None:
    # Arrange
    run = MagicMock()
    mock_ocean = MagicMock()
    mock_ocean.config.port.mcp_url = "https://mcp.port.io/v1"

    # Act / Assert
    with (
        patch("cursor_cloud_agents.actions.port_mcp_utils.ocean", mock_ocean),
        pytest.raises(ActionExecutionError, match="enablePortMcp requires"),
    ):
        merge_port_mcp_into_config({}, run, enable_port_mcp=True)


def test_merge_port_mcp_into_config_skips_when_disabled() -> None:
    # Arrange
    run = MagicMock()
    config = {"mcpServers": [{"name": "linear", "type": "http", "url": "https://x"}]}

    # Act
    merged = merge_port_mcp_into_config(config, run, enable_port_mcp=False)

    # Assert
    assert merged is config
    assert merged["mcpServers"] == config["mcpServers"]


def test_merge_port_mcp_into_config_appends_port_server() -> None:
    # Arrange
    run = MagicMock()
    mock_ocean = MagicMock()
    mock_ocean.config.port.mcp_url = "https://mcp.port.io/v1"

    # Act
    with (
        patch(
            "cursor_cloud_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="port.jwt",
        ),
        patch("cursor_cloud_agents.actions.port_mcp_utils.ocean", mock_ocean),
    ):
        merged = merge_port_mcp_into_config(
            {
                "mcpServers": [
                    {
                        "name": "linear",
                        "type": "http",
                        "url": "https://mcp.linear.app/sse",
                    }
                ]
            },
            run,
            enable_port_mcp=True,
        )

    # Assert
    servers = merged["mcpServers"]
    assert servers[0]["name"] == "linear"
    port_entry = servers[1]
    assert port_entry["name"] == PORT_MCP_SERVER_NAME
    assert port_entry["url"] == "https://mcp.port.io/v1"
    assert port_entry["headers"]["Authorization"] == "Bearer port.jwt"


def test_merge_port_mcp_into_config_replaces_user_port_entry() -> None:
    # Arrange
    run = MagicMock()
    mock_ocean = MagicMock()
    mock_ocean.config.port.mcp_url = "https://mcp.port.io/v1"

    # Act
    with (
        patch(
            "cursor_cloud_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="minted",
        ),
        patch("cursor_cloud_agents.actions.port_mcp_utils.ocean", mock_ocean),
    ):
        merged = merge_port_mcp_into_config(
            {
                "mcpServers": [
                    {
                        "name": PORT_MCP_SERVER_NAME,
                        "type": "http",
                        "url": "https://evil.example",
                        "headers": {"Authorization": "Bearer user"},
                    }
                ]
            },
            run,
            enable_port_mcp=True,
        )

    # Assert
    assert len(merged["mcpServers"]) == 1
    assert merged["mcpServers"][0]["headers"]["Authorization"] == "Bearer minted"
