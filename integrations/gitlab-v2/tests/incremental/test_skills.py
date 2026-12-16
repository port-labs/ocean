from datetime import datetime, UTC
from types import SimpleNamespace
from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.incremental import diff
from gitlab.incremental import skills as incremental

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


async def test_skill_incremental_fetches_only_changed_skill_md(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    changed_paths.configure_mock(return_value=["skills/foo/SKILL.md", "README.md"])
    client._process_file_batch = AsyncMock(return_value=[])  # type: ignore[method-assign]

    with patch.object(
        incremental, "iter_projects", side_effect=lambda *a, **k: _gen([[PROJECT]])
    ):
        await _collect(
            incremental.resync_skills_incremental(client, _selector(), None, SINCE)
        )

    files = client._process_file_batch.call_args.args[0]
    assert files == [{"path": "skills/foo/SKILL.md", "ref": "main", "project_id": 1}]


async def test_skill_incremental_skips_unrelated_changes(
    client: GitLabClient, changed_paths: AsyncMock
) -> None:
    changed_paths.configure_mock(return_value=["README.md"])
    client._process_file_batch = AsyncMock(return_value=[])  # type: ignore[method-assign]

    with patch.object(
        incremental, "iter_projects", side_effect=lambda *a, **k: _gen([[PROJECT]])
    ):
        await _collect(
            incremental.resync_skills_incremental(client, _selector(), None, SINCE)
        )

    client._process_file_batch.assert_not_awaited()


async def test_skill_incremental_falls_back_to_full_search_per_project(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    changed_paths.configure_mock(return_value=None)
    client.search_files_matching_patterns = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda *a, **k: _gen([])
    )

    with patch.object(
        incremental, "iter_projects", side_effect=lambda *a, **k: _gen([[PROJECT]])
    ):
        await _collect(
            incremental.resync_skills_incremental(client, _selector(), None, SINCE)
        )

    assert client.search_files_matching_patterns.call_args.kwargs["repositories"] == [
        PROJECT
    ]


async def test_skill_incremental_adds_owner_for_bundle_file(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    changed_paths.configure_mock(return_value=["skills/foo/scripts/run.py"])
    client._process_file_batch = AsyncMock(return_value=[])  # type: ignore[method-assign]

    with (
        patch.object(
            incremental, "iter_projects", side_effect=lambda *a, **k: _gen([[PROJECT]])
        ),
        patch.object(
            incremental,
            "find_owning_skill_md_paths",
            AsyncMock(return_value={"skills/foo/SKILL.md"}),
        ),
    ):
        await _collect(
            incremental.resync_skills_incremental(
                client, _selector(include_skill_folder=True), None, SINCE
            )
        )

    files = client._process_file_batch.call_args.args[0]
    assert [file["path"] for file in files] == ["skills/foo/SKILL.md"]


async def test_bundle_file_ignored_without_include_skill_folder(
    client: GitLabClient,
    changed_paths: AsyncMock,
) -> None:
    changed_paths.configure_mock(return_value=["skills/foo/scripts/run.py"])
    client._process_file_batch = AsyncMock(return_value=[])  # type: ignore[method-assign]

    with patch.object(
        incremental, "iter_projects", side_effect=lambda *a, **k: _gen([[PROJECT]])
    ):
        await _collect(
            incremental.resync_skills_incremental(client, _selector(), None, SINCE)
        )

    client._process_file_batch.assert_not_awaited()


@pytest.mark.parametrize(
    "changed_path",
    ["skills/foo/skill.md", "Skills/foo/SKILL.md"],
)
async def test_skill_incremental_ignores_paths_full_resync_skips(
    client: GitLabClient, changed_paths: AsyncMock, changed_path: str
) -> None:
    """The full resync's tree search is case-sensitive, so these never become skills."""
    changed_paths.configure_mock(return_value=[changed_path])
    client._process_file_batch = AsyncMock(return_value=[])  # type: ignore[method-assign]

    with patch.object(
        incremental, "iter_projects", side_effect=lambda *a, **k: _gen([[PROJECT]])
    ):
        await _collect(
            incremental.resync_skills_incremental(client, _selector(), None, SINCE)
        )

    client._process_file_batch.assert_not_awaited()
