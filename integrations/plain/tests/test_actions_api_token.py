"""The optional ``actionsApiToken``: actions use it, everything else keeps ``apiToken``."""

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
from port_ocean.config.dynamic import default_config_factory

from actions.mark_thread_done_executor import MarkThreadDoneExecutor
from plain.client import PlainClient

MAIN_TOKEN = "plainApiKey_main"
ACTIONS_TOKEN = "plainApiKey_actions"
API_URL = "https://core-api.uk.plain.com/graphql/v1"


async def _authorization_sent(config: dict[str, Any], *, for_actions: bool) -> str:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers["authorization"]
        return httpx.Response(200, json={"data": {"ok": True}})

    mock_ocean = MagicMock()
    mock_ocean.integration_config = {"api_url": API_URL, **config}
    mock_ocean.config.integration.identifier = "plain"
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with patch("plain.client.ocean", mock_ocean):
        client = PlainClient(http_client=http_client, for_actions=for_actions)
    async with http_client:
        await client.execute("query { ok }")
    return seen["authorization"]


@pytest.mark.asyncio
async def test_actions_client_uses_the_actions_token_when_configured() -> None:
    config = {"api_token": MAIN_TOKEN, "actions_api_token": ACTIONS_TOKEN}
    assert await _authorization_sent(config, for_actions=True) == (
        f"Bearer {ACTIONS_TOKEN}"
    )


@pytest.mark.asyncio
async def test_other_clients_keep_the_main_token_when_actions_token_is_set() -> None:
    config = {"api_token": MAIN_TOKEN, "actions_api_token": ACTIONS_TOKEN}
    assert await _authorization_sent(config, for_actions=False) == (
        f"Bearer {MAIN_TOKEN}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unset", [{}, {"actions_api_token": None}, {"actions_api_token": ""}]
)
async def test_actions_client_falls_back_to_the_main_token(
    unset: dict[str, Any],
) -> None:
    config = {"api_token": MAIN_TOKEN, **unset}
    assert await _authorization_sent(config, for_actions=True) == f"Bearer {MAIN_TOKEN}"


def test_executors_build_their_client_for_actions() -> None:
    with patch("actions.abstract_plain_executor.PlainClient") as client_class:
        MarkThreadDoneExecutor()
    client_class.assert_called_once_with(for_actions=True)


def test_spec_declares_an_optional_secret_actions_token() -> None:
    spec = json.loads(Path(".port/spec.json").read_text())
    item = next(i for i in spec["configurations"] if i["name"] == "actionsApiToken")
    assert item["required"] is False
    assert item["sensitive"] is True
    assert "default" not in item

    model = default_config_factory(spec["configurations"])
    assert model(api_token=MAIN_TOKEN).model_dump().get("actions_api_token") in (
        None,
        "",
    )
