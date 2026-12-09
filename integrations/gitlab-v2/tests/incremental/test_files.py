from datetime import datetime, timezone
import asyncio
from typing import Any, AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.incremental import diff
from gitlab.incremental import files
from gitlab.helpers.utils import build_search_query

pytestmark = pytest.mark.asyncio

SINCE = datetime(2026, 10, 18, 9, 0, tzinfo=timezone.utc)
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


async def test_changed_files_fall_back_to_tree_walk(
    client: GitLabClient, changed_paths: AsyncMock
) -> None:
    query = build_search_query("**/*.yaml")
    changed_paths.configure_mock(return_value=None)
    client._process_file_batch = AsyncMock(  # type: ignore[method-assign]
        side_effect=lambda batch, repo, skip_parsing: batch
    )
    full_walk_batch = [{"path": "full/a.yaml", "project_id": 1}]

    with patch.object(
        client,
        "_match_files_with_repository_tree",
        side_effect=lambda *args, **kwargs: _gen([full_walk_batch]),
    ) as tree_walk:
        batches = await _collect(
            files._search_changed_files_in_repository(
                client, PROJECT, "blobs", query, SINCE
            )
        )

    assert batches == [full_walk_batch]
    tree_walk.assert_called_once_with(PROJECT, query)


async def test_changed_files_filtered_by_pattern(
    client: GitLabClient, changed_paths: AsyncMock
) -> None:
    query = build_search_query("**/*.yaml")
    changed_paths.configure_mock(return_value=["a/b/app.yaml", "README.md"])
    client._process_file_batch = AsyncMock(  # type: ignore[method-assign]
        side_effect=lambda batch, repo, skip_parsing: batch
    )
    client._match_files_with_repository_tree = MagicMock()  # type: ignore[method-assign]

    batches = await _collect(
        files._search_changed_files_in_repository(
            client, PROJECT, "blobs", query, SINCE
        )
    )

    assert [[file["path"] for file in batch] for batch in batches] == [["a/b/app.yaml"]]
    assert batches[0][0]["ref"] == "main"
    assert batches[0][0]["project_id"] == 1
    client._match_files_with_repository_tree.assert_not_called()


async def test_changed_files_none_matching_yields_nothing(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    query = build_search_query("**/*.yaml")
    changed_paths.configure_mock(return_value=["README.md"])
    client._process_file_batch = AsyncMock()  # type: ignore[method-assign]
    client._match_files_with_repository_tree = MagicMock()  # type: ignore[method-assign]

    batches = await _collect(
        files._search_changed_files_in_repository(
            client, PROJECT, "blobs", query, SINCE
        )
    )

    assert batches == []
    client._process_file_batch.assert_not_awaited()
    client._match_files_with_repository_tree.assert_not_called()


async def test_full_project_search_does_not_read_the_diff(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    """The plain search never asks for changed paths: only the changed-files search does."""
    query = build_search_query("*.yaml")
    client.get_projects = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda *args, **kwargs: _gen([[PROJECT]])
    )
    changed_paths.configure_mock()
    client._process_file_batch = AsyncMock(  # type: ignore[method-assign]
        side_effect=lambda batch, repo, skip_parsing: batch
    )
    found = [{"path": "a.yaml", "project_id": 1}]

    with patch.object(
        client,
        "_match_files_with_project_search",
        side_effect=lambda *args, **kwargs: _gen([found]),
    ) as project_search:
        batches = await _collect(
            client.search_files_in_projects("blobs", query, should_use_tree=False)
        )

    assert batches == [found]
    project_search.assert_called_once_with("group/repo", "blobs", query)
    changed_paths.assert_not_awaited()


async def test_search_changed_files_searches_each_repository(
    client: GitLabClient,
) -> None:
    since = datetime(2026, 10, 18, tzinfo=timezone.utc)
    query = build_search_query("**/*.json")
    changed = [{"path": "a.json", "project_id": "123"}]
    project_a = {
        "id": 1,
        "path_with_namespace": "group/a",
        "default_branch": "main",
    }
    project_b = {
        "id": 2,
        "path_with_namespace": "group/b",
        "default_branch": "main",
    }
    with (
        patch.object(
            client,
            "get_project",
            side_effect=lambda path: {"group/a": project_a, "group/b": project_b}[path],
        ),
        patch.object(
            files,
            "_search_changed_files_in_repository",
            side_effect=lambda *args, **kwargs: _gen([changed]),
        ) as mock_search,
    ):
        results = [
            batch
            async for batch in files.search_changed_files(
                client, "blobs", query, since, repositories=["group/a", "group/b"]
            )
        ]

    assert results == [changed, changed]
    assert mock_search.call_args_list == [
        call(client, project_a, "blobs", query, since, False),
        call(client, project_b, "blobs", query, since, False),
    ]


async def test_changed_files_search_respects_max_concurrent(
    client: GitLabClient,
) -> None:
    since = datetime(2026, 10, 18, tzinfo=timezone.utc)
    query = build_search_query("**/*.json")
    projects = [
        {"id": i, "path_with_namespace": f"group/p{i}", "default_branch": "main"}
        for i in range(5)
    ]
    running = 0
    peak = 0

    async def _search(*args: Any, **kwargs: Any) -> AsyncGenerator[Any, None]:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        yield [{"path": "a.json"}]

    with (
        patch.object(
            client,
            "get_projects",
            side_effect=lambda *args, **kwargs: _gen([projects]),
        ),
        patch.object(files, "_search_changed_files_in_repository", side_effect=_search),
    ):
        results = [
            batch
            async for batch in files.search_changed_files(
                client, "blobs", query, since, max_concurrent=2
            )
        ]

    assert len(results) == 5
    assert peak <= 2
