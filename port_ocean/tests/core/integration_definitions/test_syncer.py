import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from loguru import logger

from port_ocean.clients.port.client import PortClient
from port_ocean.core.handlers.actions.definition import ActionsModel
from port_ocean.core.integration_definitions import syncer
from port_ocean.core.integration_definitions.base import DefinitionModel
from port_ocean.core.integration_definitions.manifest import build_manifest
from port_ocean.core.integration_definitions.spec import SpecModel
from port_ocean.core.integration_definitions.syncer import (
    RUNTIME_DEFINITIONS_FEATURE_FLAG,
    build_definitions,
    sync_definitions,
)
from port_ocean.core.integrations.base import BaseIntegration

_CONTENT: dict[str, dict[str, Any]] = {
    "spec": {
        "type": "demo",
        "version": "1.2.3",
        "description": "demo",
        "icon": "Demo",
        "configurations": [],
        "actionsProcessingEnabled": True,
        "unknownKey": 1,
    },
    "actions": {"actions": []},
}
_DEFINITIONS: dict[str, DefinitionModel] = {
    "spec": SpecModel.model_validate(_CONTENT["spec"]),
    "actions": ActionsModel.model_validate(_CONTENT["actions"]),
}

_SHAS = build_manifest(_DEFINITIONS).definitions_sha
_URL = "https://port/v1/integration/my-installation/definitions"

Reply = tuple[int, dict[str, Any]] | Exception


def _served(**overrides: Any) -> Reply:
    """What Port answers to GET, by default the definitions the integration has."""
    return 200, {
        "ok": True,
        "source": "release",
        "version": "1.2.3",
        "definitionsSha": _SHAS,
        "definitions": {},
        "notPublished": [],
        **overrides,
    }


class FakePort:
    """Answers with the queued replies and records the requests."""

    def __init__(
        self,
        *replies: Reply,
        feature_flags: list[str] | None = None,
    ) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []
        self.feature_flags = (
            [RUNTIME_DEFINITIONS_FEATURE_FLAG]
            if feature_flags is None
            else feature_flags
        )
        self._client: PortClient | None = None

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        return httpx.Response(status, json=body)

    def client(self) -> PortClient:
        if self._client is not None:
            return self._client
        auth = MagicMock(api_url="https://port/v1")
        auth.headers = AsyncMock(return_value={"Authorization": "Bearer t"})
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(self._handle))
        with patch(
            "port_ocean.clients.port.client.get_internal_http_client",
            return_value=http_client,
        ):
            port = PortClient(
                "https://port",
                "client-id",
                "client-secret",
                "my-installation",
                "demo",
                "1.0.0",
            )
        port.auth = auth
        port.get_organization_feature_flags = AsyncMock(  # type: ignore[method-assign]
            return_value=self.feature_flags
        )
        self._client = port
        return port


@pytest.fixture
def logs() -> Iterator[list[str]]:
    messages: list[str] = []
    handler_id = logger.add(lambda message: messages.append(str(message)))
    yield messages
    logger.remove(handler_id)


async def _sync(
    port: FakePort,
    build: Callable[..., dict[str, DefinitionModel]] = lambda *_: _DEFINITIONS,
) -> str | None:
    with patch.object(syncer, "build_definitions", build):
        return await sync_definitions(
            port.client(), BaseIntegration, Path("."), "1.2.3"
        )


async def test_sends_nothing_when_runtime_publish_is_disabled(logs: list[str]) -> None:
    # Arrange
    port = FakePort(_served(), feature_flags=[])

    # Act
    result = await _sync(port)

    # Assert
    assert result is None
    assert port.requests == []
    assert RUNTIME_DEFINITIONS_FEATURE_FLAG in logs[-1]


async def test_sends_nothing_when_port_has_the_same_definitions() -> None:
    # Arrange
    port = FakePort(_served())

    # Act
    result = await _sync(port)

    # Assert
    assert result == "unchanged"
    [request] = port.requests
    assert request.method == "GET"
    assert str(request.url) == _URL


@pytest.mark.parametrize(
    "served",
    [
        {"definitionsSha": {}},
        {"definitionsSha": {**_SHAS, "actions": "other"}},
        {"definitionsSha": {**_SHAS, "factory-executor": "removed since"}},
        {"version": "1.2.2"},
    ],
)
async def test_sends_all_the_definitions_when_something_differs(
    served: dict[str, Any],
) -> None:
    # Arrange
    port = FakePort(_served(**served), (200, {"ok": True, "result": "stored"}))

    # Act
    result = await _sync(port)

    # Assert
    assert result == "stored"
    _, put = port.requests
    assert put.method == "PUT"
    assert str(put.url) == _URL
    body = json.loads(put.content)
    assert body == {
        "version": "1.2.3",
        "instanceId": body["instanceId"],
        "definitions": _CONTENT,
    }


@pytest.mark.parametrize(
    "failure", [(500, {}), (409, {}), httpx.ConnectError("refused")]
)
async def test_http_errors_fail_without_retrying(
    failure: Reply, logs: list[str]
) -> None:
    # Arrange
    port = FakePort(failure)

    # Act
    result = await _sync(port)

    # Assert
    assert result is None
    assert len(port.requests) == 1
    assert "Failed to sync integration definitions" in logs[-1]


@pytest.mark.parametrize("status", [400, 403, 404, 422])
async def test_client_errors_are_logged_and_not_retried(
    status: int, logs: list[str]
) -> None:
    # Arrange
    port = FakePort((status, {"error": "nope {braces}"}))

    # Act
    result = await _sync(port)

    # Assert
    assert result is None
    assert len(port.requests) == 1
    [message] = logs
    assert f"status {status}" in message
    assert "nope {braces}" in message


async def test_oversized_definitions_get_a_clear_error(logs: list[str]) -> None:
    # Arrange
    port = FakePort(_served(definitionsSha={}), (413, {}))

    # Act
    result = await _sync(port)

    # Assert
    assert result is None
    assert len(port.requests) == 2
    assert "too large to store" in logs[-1]


async def test_sends_nothing_when_a_definition_fails_to_build() -> None:
    # Arrange
    port = FakePort()

    # Act
    result = await _sync(port, MagicMock(side_effect=ValueError("bad schema")))

    # Assert
    assert result is None
    assert port.requests == []


async def test_sends_nothing_outside_an_integration_directory(tmp_path: Path) -> None:
    # Arrange
    port = FakePort()

    # Act
    result = await sync_definitions(port.client(), BaseIntegration, tmp_path, "1.2.3")

    # Assert
    assert result is None
    assert port.requests == []


def test_build_definitions_leaves_out_what_the_integration_does_not_have(
    tmp_path: Path,
) -> None:
    # Arrange
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text(json.dumps(_CONTENT["spec"]))
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "demo"\nversion = "1.2.3"\n'
    )

    # Act / Assert
    assert set(build_definitions(BaseIntegration, tmp_path)) == {"spec"}


def test_build_definitions_raises_when_one_fails(tmp_path: Path) -> None:
    # Arrange: a spec without a pyproject.toml cannot be built
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text(json.dumps(_CONTENT["spec"]))

    # Act / Assert
    with pytest.raises(FileNotFoundError):
        build_definitions(BaseIntegration, tmp_path)
