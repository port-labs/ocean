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


async def _authorization_sent(api_token: str | None) -> str:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers["authorization"]
        return httpx.Response(200, json={"data": {"ok": True}})

    mock_ocean = MagicMock()
    mock_ocean.integration_config = {"api_token": MAIN_TOKEN, "api_url": API_URL}
    mock_ocean.config.integration.identifier = "plain"
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with patch("plain.client.ocean", mock_ocean):
        client = PlainClient(http_client=http_client, api_token=api_token)
    async with http_client:
        await client.execute("query { ok }")
    return seen["authorization"]


@pytest.mark.asyncio
async def test_client_uses_the_api_token_it_is_given() -> None:
    assert await _authorization_sent(ACTIONS_TOKEN) == f"Bearer {ACTIONS_TOKEN}"


@pytest.mark.asyncio
@pytest.mark.parametrize("not_given", [None, ""])
async def test_client_falls_back_to_the_configured_api_token(
    not_given: str | None,
) -> None:
    assert await _authorization_sent(not_given) == f"Bearer {MAIN_TOKEN}"


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({"api_token": MAIN_TOKEN, "actions_api_token": ACTIONS_TOKEN}, ACTIONS_TOKEN),
        ({"api_token": MAIN_TOKEN}, None),
        ({"api_token": MAIN_TOKEN, "actions_api_token": None}, None),
        ({"api_token": MAIN_TOKEN, "actions_api_token": ""}, ""),
    ],
)
def test_executors_pass_the_actions_token_to_their_client(
    config: dict[str, Any], expected: str | None
) -> None:
    with (
        patch("actions.abstract_plain_executor.ocean") as mock_ocean,
        patch("actions.abstract_plain_executor.PlainClient") as client_class,
    ):
        mock_ocean.integration_config = config
        MarkThreadDoneExecutor()
    client_class.assert_called_once_with(api_token=expected)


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
