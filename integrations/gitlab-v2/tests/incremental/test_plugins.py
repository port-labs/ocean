from datetime import datetime, UTC
from types import SimpleNamespace
from typing import Any, cast
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.incremental import diff
from gitlab.incremental import plugins as incremental

pytestmark = pytest.mark.asyncio

SINCE = datetime(2026, 10, 18, 9, 0, tzinfo=UTC)
PROJECT: dict[str, Any] = {
    "id": 1,
    "path_with_namespace": "group/repo",
    "default_branch": "main",
}
SKILL_GLOBS = ["skills/**/SKILL.md"]


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    try:
        mock_app = MagicMock()
        mock_app.config.integration.config = {
            "gitlab_host": "https://gitlab.example.com",
            "gitlab_token": "test-token",
        }
        mock_app.cache_provider = AsyncMock()
        mock_app.cache_provider.get.return_value = None
        initialize_port_ocean_context(mock_app)
    except PortOceanContextAlreadyInitializedError:
        pass


@pytest.fixture
def client() -> GitLabClient:
    return GitLabClient("https://gitlab.example.com", "test-token")


@pytest.fixture
def changed_paths(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """The diff every kind asks; tests set what it returns."""
    mock = AsyncMock()
    monkeypatch.setattr(diff, "changed_paths_since", mock)
    return mock


async def _gen(items: list[Any]) -> AsyncGenerator[Any, None]:
    for item in items:
        yield item


async def _collect(stream: Any) -> list[Any]:
    return [item async for item in stream]


def _selector(
    globs: list[str] | None = None, include_skill_folder: bool = False
) -> Any:
    return SimpleNamespace(
        paths=[SimpleNamespace(path=glob, repos=[]) for glob in globs or SKILL_GLOBS],
        include_skill_folder=include_skill_folder,
    )


async def test_plugin_changed_when_compare_unavailable(
    client: GitLabClient, changed_paths: AsyncMock
) -> None:
    changed_paths.configure_mock(return_value=None)

    assert await incremental._plugin_changed(client, PROJECT, SINCE, ["claude"]) is True


async def test_plugin_changed_on_manifest_change(
    client: GitLabClient, changed_paths: AsyncMock
) -> None:
    changed_paths.configure_mock(
        return_value=["README.md", ".claude-plugin/plugin.json"]
    )

    assert await incremental._plugin_changed(client, PROJECT, SINCE, ["claude"]) is True


async def test_plugin_unchanged_for_unrelated_paths(
    client: GitLabClient, changed_paths: AsyncMock
) -> None:
    changed_paths.configure_mock(return_value=["src/app.py"])

    assert (
        await incremental._plugin_changed(client, PROJECT, SINCE, ["claude"]) is False
    )


async def test_plugin_incremental_rebuilds_only_touched_projects(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    touched = {
        "id": 1,
        "path_with_namespace": "group/touched",
        "default_branch": "main",
    }
    untouched = {
        "id": 2,
        "path_with_namespace": "group/quiet",
        "default_branch": "main",
    }
    changed_paths.configure_mock(
        side_effect=lambda _client, project_path, *_: (
            [".claude-plugin/plugin.json"]
            if project_path == touched["path_with_namespace"]
            else ["src/app.py"]
        )
    )
    rebuilt = [{"plugin": {"name": "p"}, "repo": touched, "__branch": "main"}]

    with (
        patch.object(
            incremental,
            "iter_projects",
            side_effect=lambda *a, **k: _gen([[touched, untouched]]),
        ),
        patch.object(
            incremental, "plugins_for_projects", AsyncMock(return_value=rebuilt)
        ) as rebuild,
    ):
        batches = await _collect(
            incremental.resync_plugins_incremental(
                client,
                cast(Any, SimpleNamespace(providers=["claude"], repos=[])),
                None,
                SINCE,
            )
        )

    assert batches == [rebuilt]
    assert rebuild.call_args.args[1] == [touched]
