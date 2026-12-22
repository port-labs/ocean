from datetime import datetime, UTC
from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.incremental import diff
from gitlab.incremental import folders

pytestmark = pytest.mark.asyncio

SINCE = datetime(2026, 10, 18, 9, 0, tzinfo=UTC)
PROJECT: dict[str, Any] = {
    "id": 1,
    "path_with_namespace": "group/repo",
    "default_branch": "main",
}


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


async def test_changed_folders_yield_only_changed_children(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    changed_paths.configure_mock(
        return_value=["docs/api/v1/openapi.yaml", "docs/readme.md", "other/x.txt"]
    )
    tree_items = [
        {"type": "tree", "path": "docs/api"},
        {"type": "tree", "path": "docs/unchanged"},
        {"type": "blob", "path": "docs/readme.md"},
    ]
    client.get_repository_tree = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda *args, **kwargs: _gen([tree_items])
    )

    batches = await _collect(
        folders.get_changed_repository_folders(client, "docs", "group/repo", SINCE)
    )

    assert batches == [
        [
            {
                "folder": {"type": "tree", "path": "docs/api"},
                "repo": PROJECT,
                "__branch": "main",
            }
        ]
    ]
    assert client.get_repository_tree.call_args.args[1] == "docs"


async def test_unreadable_project_yields_no_folders(
    client: GitLabClient, changed_paths: AsyncMock
) -> None:
    """An explicit branch skips the project's default branch, so an empty project must stop here."""
    client.get_project = AsyncMock(return_value={})  # type: ignore[method-assign]
    changed_paths.configure_mock()

    batches = await _collect(
        folders.get_changed_repository_folders(
            client, "docs", "group/repo", SINCE, branch="dev"
        )
    )

    assert batches == []
    changed_paths.assert_not_awaited()


async def test_changed_folders_list_each_parent_once_and_together(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    """Folders under different parents are all returned, one listing per parent."""
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    changed_paths.configure_mock(return_value=["a/x/f.txt", "a/y/f.txt", "b/z/f.txt"])
    listings = {
        "a": [{"type": "tree", "path": "a/x"}, {"type": "tree", "path": "a/y"}],
        "b": [{"type": "tree", "path": "b/z"}, {"type": "tree", "path": "b/other"}],
    }
    client.get_repository_tree = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda project, parent, *a, **k: _gen([listings[parent]])
    )

    batches = await _collect(
        folders.get_changed_repository_folders(client, "*/*", "group/repo", SINCE)
    )

    found = sorted(row["folder"]["path"] for batch in batches for row in batch)
    assert found == ["a/x", "a/y", "b/z"]
    assert client.get_repository_tree.call_count == 2


async def test_changed_folders_ignore_malformed_tree_entries(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    """A tree entry missing ``type`` or ``path`` is skipped, not a KeyError."""
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    changed_paths.configure_mock(return_value=["docs/api/v1/openapi.yaml"])
    tree_items = [
        {"type": "tree"},
        {"path": "docs/api"},
        {},
        {"type": "tree", "path": "docs/api"},
    ]
    client.get_repository_tree = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda *args, **kwargs: _gen([tree_items])
    )

    batches = await _collect(
        folders.get_changed_repository_folders(client, "docs", "group/repo", SINCE)
    )

    assert [[row["folder"]["path"] for row in batch] for batch in batches] == [
        ["docs/api"]
    ]


async def test_changed_folders_fall_back_to_full_listing(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    changed_paths.configure_mock(return_value=None)
    tree_items = [
        {"type": "tree", "path": "docs/api"},
        {"type": "tree", "path": "docs/unchanged"},
    ]
    client.get_repository_tree = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda *args, **kwargs: _gen([tree_items])
    )

    batches = await _collect(
        folders.get_changed_repository_folders(client, "docs", "group/repo", SINCE)
    )

    assert [[row["folder"]["path"] for row in batch] for batch in batches] == [
        ["docs/api", "docs/unchanged"]
    ]
    client.get_project.assert_awaited_once()


async def test_changed_folders_none_changed_yields_nothing(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    changed_paths.configure_mock(return_value=["other/x.txt"])
    client.get_repository_tree = MagicMock()  # type: ignore[method-assign]

    batches = await _collect(
        folders.get_changed_repository_folders(client, "docs", "group/repo", SINCE)
    )

    assert batches == []
    client.get_repository_tree.assert_not_called()
