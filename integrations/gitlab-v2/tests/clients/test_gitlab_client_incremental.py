from datetime import datetime, timedelta, timezone
from typing import Any, AsyncGenerator, Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.cache.memory import InMemoryCacheProvider
from port_ocean.context.ocean import initialize_port_ocean_context, ocean
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from gitlab.clients.gitlab_client import GitLabClient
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


async def _gen(items: list[Any]) -> AsyncGenerator[Any, None]:
    for item in items:
        yield item


async def _collect(stream: Any) -> list[Any]:
    return [item async for item in stream]


def _push(
    created_at: str, commit_from: str | None, ref: str = "main"
) -> dict[str, Any]:
    return {
        "created_at": created_at,
        "push_data": {"ref": ref, "ref_type": "branch", "commit_from": commit_from},
    }


def _mock_rest(
    client: GitLabClient,
    events: list[dict[str, Any]],
    commits: dict[str, dict[str, Any]],
    tip_committed_date: str | None = "2026-10-01T00:00:00+00:00",
) -> None:
    # The real feed keeps older pushes too, so it reaches back past the cursor.
    feed = [*events, _push("2026-10-18T08:00:00Z", "BEFORE_CURSOR")]

    async def send_api_request(
        method: str, path: str, params: dict[str, Any] | None = None, **_: Any
    ) -> Any:
        if path.endswith("/events"):
            assert params is not None
            size, page = params["per_page"], params["page"]
            return feed[(page - 1) * size : page * size]
        sha = path.rsplit("/", 1)[-1]
        if sha == "main":
            return {"committed_date": tip_committed_date}
        return commits[sha]

    client.rest.send_api_request = AsyncMock(side_effect=send_api_request)  # type: ignore[method-assign]


async def test_changed_paths_compares_from_branch_tip_before_first_push(
    client: GitLabClient,
) -> None:
    _mock_rest(
        client,
        # GitLab lists events newest first.
        [_push("2026-10-18T11:00:00Z", "C1"), _push("2026-10-18T10:00:00Z", "C0")],
        {"C0": {"id": "C0", "parent_ids": ["P"]}},
    )
    client.compare_repository = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "diffs": [
                {"new_path": "a.yaml", "deleted_file": False},
                {"new_path": "gone.yaml", "deleted_file": True},
            ]
        }
    )

    result = await client.changed_paths_since(
        PROJECT["path_with_namespace"], SINCE, "main"
    )

    assert result == ["a.yaml"]
    client.compare_repository.assert_awaited_once_with("group/repo", "C0", "main")


async def test_late_pushed_commit_is_not_skipped(client: GitLabClient) -> None:
    """A commit made before the cursor but pushed after it must be compared.

    C was committed before the cursor, so a commit-time lookup would pick C as the base
    and drop C's own changes. The push event says the branch tip was C0 before the push,
    so the compare starts there and includes C.
    """
    _mock_rest(
        client,
        [_push("2026-10-18T10:00:00Z", "C0")],
        {"C0": {"id": "C0", "parent_ids": ["P"]}},
    )
    client.compare_repository = AsyncMock(  # type: ignore[method-assign]
        return_value={"diffs": [{"new_path": "late.yaml", "deleted_file": False}]}
    )

    assert await client.changed_paths_since(
        PROJECT["path_with_namespace"], SINCE, "main"
    ) == ["late.yaml"]
    assert client.compare_repository.call_args.args[1] == "C0"


async def test_pushes_to_other_refs_are_ignored(client: GitLabClient) -> None:
    _mock_rest(client, [_push("2026-10-18T10:00:00Z", "C0", ref="feature")], {})
    client.compare_repository = AsyncMock()  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        == []
    )
    client.compare_repository.assert_not_awaited()


async def test_pushes_are_read_across_pages_until_cursor(client: GitLabClient) -> None:
    """Events are newest first; paging stops at the page holding the cursor."""
    base = datetime(2026, 10, 19, 12, 0, tzinfo=timezone.utc)
    # More than one page (100) of pushes to main, all after the cursor, newest first.
    pushes = [
        _push((base - timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ"), f"C{i}")
        for i in range(101)
    ]
    _mock_rest(client, pushes, {"C100": {"id": "C100", "parent_ids": ["C99"]}})
    client.compare_repository = AsyncMock(  # type: ignore[method-assign]
        return_value={"diffs": [{"new_path": "a.yaml", "deleted_file": False}]}
    )

    assert await client.changed_paths_since(
        PROJECT["path_with_namespace"], SINCE, "main"
    ) == ["a.yaml"]

    # The oldest push after the cursor is the one whose parent state is the base.
    client.compare_repository.assert_awaited_once_with("group/repo", "C100", "main")
    event_calls = [
        call.kwargs["params"]
        for call in client.rest.send_api_request.call_args_list  # type: ignore[attr-defined]
        if call.args[1].endswith("/events")
    ]
    assert [params["page"] for params in event_calls] == [1, 2]
    assert all(params["action"] == "pushed" for params in event_calls)


async def test_unreadable_push_events_need_full_listing(client: GitLabClient) -> None:
    """A GET 403/404 on the events comes back as {}; that must not read as "no pushes"."""
    client.rest.send_api_request = AsyncMock(return_value={})  # type: ignore[method-assign]
    client.compare_repository = AsyncMock()  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )
    client.compare_repository.assert_not_awaited()


@pytest.fixture
def run_cache() -> Iterator[dict[str, Any]]:
    """An in-memory cache provider, so the per-run cache behaves as it does during a sync."""
    store: dict[str, Any] = {}

    async def get(key: str) -> Any:
        return store.get(key)

    async def set_(key: str, value: Any) -> None:
        store[key] = value

    cache = MagicMock()
    cache.get = AsyncMock(side_effect=get)
    cache.set = AsyncMock(side_effect=set_)
    with patch.object(ocean.app, "cache_provider", cache):
        yield store


@pytest.mark.usefixtures("run_cache")
@pytest.mark.usefixtures("run_cache")
async def test_no_push_after_cursor_is_unchanged(client: GitLabClient) -> None:
    """No push event means no change, even when the branch tip is newer than the cursor."""
    _mock_rest(client, [], {}, tip_committed_date="2026-10-20T00:00:00+00:00")
    client.compare_repository = AsyncMock()  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        == []
    )
    client.compare_repository.assert_not_awaited()


async def test_branch_created_after_cursor_needs_full_listing(
    client: GitLabClient,
) -> None:
    push = _push("2026-10-18T10:00:00Z", None)
    push["push_data"]["action"] = "created"
    _mock_rest(client, [push], {})
    client.compare_repository = AsyncMock()  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )
    client.compare_repository.assert_not_awaited()


async def test_changed_paths_none_for_root_base_commit(client: GitLabClient) -> None:
    _mock_rest(
        client,
        [_push("2026-10-18T10:00:00Z", "C0")],
        {"C0": {"id": "C0", "parent_ids": []}},
    )
    client.compare_repository = AsyncMock()  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )
    client.compare_repository.assert_not_awaited()


async def test_changed_paths_none_on_compare_timeout(client: GitLabClient) -> None:
    _mock_rest(
        client,
        [_push("2026-10-18T10:00:00Z", "C0")],
        {"C0": {"id": "C0", "parent_ids": ["P"]}},
    )
    client.compare_repository = AsyncMock(  # type: ignore[method-assign]
        return_value={"diffs": [], "compare_timeout": True}
    )

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )


async def test_compare_without_diffs_needs_full_listing(client: GitLabClient) -> None:
    """A 403/404 compare comes back as {} and must not read as "nothing changed"."""
    _mock_rest(
        client,
        [_push("2026-10-18T10:00:00Z", "C0")],
        {"C0": {"id": "C0", "parent_ids": ["P"]}},
    )
    client.compare_repository = AsyncMock(return_value={})  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )


async def test_unreadable_base_commit_needs_full_listing(client: GitLabClient) -> None:
    _mock_rest(client, [_push("2026-10-18T10:00:00Z", "C0")], {"C0": {}})
    client.compare_repository = AsyncMock()  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )
    client.compare_repository.assert_not_awaited()


async def test_feed_ending_before_cursor_needs_full_listing(
    client: GitLabClient,
) -> None:
    """The feed runs out before reaching the cursor, so a push after it may be missing."""
    client.rest.send_api_request = AsyncMock(  # type: ignore[method-assign]
        return_value=[_push("2026-10-18T11:00:00Z", "C1")]
    )
    client.compare_repository = AsyncMock()  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )
    client.compare_repository.assert_not_awaited()


async def test_changed_paths_none_on_http_error(client: GitLabClient) -> None:
    _mock_rest(
        client,
        [_push("2026-10-18T10:00:00Z", "C0")],
        {"C0": {"id": "C0", "parent_ids": ["P"]}},
    )
    client.compare_repository = AsyncMock(  # type: ignore[method-assign]
        side_effect=httpx.ConnectError("boom")
    )

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )


async def test_changed_files_fall_back_to_tree_walk(client: GitLabClient) -> None:
    query = build_search_query("**/*.yaml")
    client.changed_paths_since = AsyncMock(return_value=None)  # type: ignore[method-assign]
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
            client._search_changed_files_in_repository(PROJECT, "blobs", query, SINCE)
        )

    assert batches == [full_walk_batch]
    tree_walk.assert_called_once_with(PROJECT, query)


async def test_changed_files_filtered_by_pattern(client: GitLabClient) -> None:
    query = build_search_query("**/*.yaml")
    client.changed_paths_since = AsyncMock(  # type: ignore[method-assign]
        return_value=["a/b/app.yaml", "README.md"]
    )
    client._process_file_batch = AsyncMock(  # type: ignore[method-assign]
        side_effect=lambda batch, repo, skip_parsing: batch
    )
    client._match_files_with_repository_tree = MagicMock()  # type: ignore[method-assign]

    batches = await _collect(
        client._search_changed_files_in_repository(PROJECT, "blobs", query, SINCE)
    )

    assert [[file["path"] for file in batch] for batch in batches] == [["a/b/app.yaml"]]
    assert batches[0][0]["ref"] == "main"
    assert batches[0][0]["project_id"] == 1
    client._match_files_with_repository_tree.assert_not_called()


async def test_changed_files_none_matching_yields_nothing(
    client: GitLabClient,
) -> None:
    query = build_search_query("**/*.yaml")
    client.changed_paths_since = AsyncMock(  # type: ignore[method-assign]
        return_value=["README.md"]
    )
    client._process_file_batch = AsyncMock()  # type: ignore[method-assign]
    client._match_files_with_repository_tree = MagicMock()  # type: ignore[method-assign]

    batches = await _collect(
        client._search_changed_files_in_repository(PROJECT, "blobs", query, SINCE)
    )

    assert batches == []
    client._process_file_batch.assert_not_awaited()
    client._match_files_with_repository_tree.assert_not_called()


async def test_full_project_search_does_not_read_the_diff(
    client: GitLabClient,
) -> None:
    """The plain search never asks for changed paths: only the changed-files search does."""
    query = build_search_query("*.yaml")
    client.get_projects = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda *args, **kwargs: _gen([[PROJECT]])
    )
    client.changed_paths_since = AsyncMock()  # type: ignore[method-assign]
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
    client.changed_paths_since.assert_not_awaited()


async def test_changed_folders_yield_only_changed_children(
    client: GitLabClient,
) -> None:
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    client.changed_paths_since = AsyncMock(  # type: ignore[method-assign]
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
        client.get_changed_repository_folders("docs", "group/repo", SINCE)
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


async def test_unreadable_project_yields_no_folders(client: GitLabClient) -> None:
    """An explicit branch skips the project's default branch, so an empty project must stop here."""
    client.get_project = AsyncMock(return_value={})  # type: ignore[method-assign]
    client.changed_paths_since = AsyncMock()  # type: ignore[method-assign]

    batches = await _collect(
        client.get_changed_repository_folders("docs", "group/repo", SINCE, branch="dev")
    )

    assert batches == []
    client.changed_paths_since.assert_not_awaited()


async def test_changed_folders_list_each_parent_once_and_together(
    client: GitLabClient,
) -> None:
    """Folders under different parents are all returned, one listing per parent."""
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    client.changed_paths_since = AsyncMock(  # type: ignore[method-assign]
        return_value=["a/x/f.txt", "a/y/f.txt", "b/z/f.txt"]
    )
    listings = {
        "a": [{"type": "tree", "path": "a/x"}, {"type": "tree", "path": "a/y"}],
        "b": [{"type": "tree", "path": "b/z"}, {"type": "tree", "path": "b/other"}],
    }
    client.get_repository_tree = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda project, parent, *a, **k: _gen([listings[parent]])
    )

    batches = await _collect(
        client.get_changed_repository_folders("*/*", "group/repo", SINCE)
    )

    found = sorted(row["folder"]["path"] for batch in batches for row in batch)
    assert found == ["a/x", "a/y", "b/z"]
    assert client.get_repository_tree.call_count == 2


async def test_changed_folders_ignore_malformed_tree_entries(
    client: GitLabClient,
) -> None:
    """A tree entry missing ``type`` or ``path`` is skipped, not a KeyError."""
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    client.changed_paths_since = AsyncMock(  # type: ignore[method-assign]
        return_value=["docs/api/v1/openapi.yaml"]
    )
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
        client.get_changed_repository_folders("docs", "group/repo", SINCE)
    )

    assert [[row["folder"]["path"] for row in batch] for batch in batches] == [
        ["docs/api"]
    ]


async def test_changed_folders_fall_back_to_full_listing(
    client: GitLabClient,
) -> None:
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    client.changed_paths_since = AsyncMock(return_value=None)  # type: ignore[method-assign]
    tree_items = [
        {"type": "tree", "path": "docs/api"},
        {"type": "tree", "path": "docs/unchanged"},
    ]
    client.get_repository_tree = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda *args, **kwargs: _gen([tree_items])
    )

    batches = await _collect(
        client.get_changed_repository_folders("docs", "group/repo", SINCE)
    )

    assert [[row["folder"]["path"] for row in batch] for batch in batches] == [
        ["docs/api", "docs/unchanged"]
    ]
    client.get_project.assert_awaited_once()


async def test_changed_folders_none_changed_yields_nothing(
    client: GitLabClient,
) -> None:
    client.get_project = AsyncMock(return_value=PROJECT)  # type: ignore[method-assign]
    client.changed_paths_since = AsyncMock(  # type: ignore[method-assign]
        return_value=["other/x.txt"]
    )
    client.get_repository_tree = MagicMock()  # type: ignore[method-assign]

    batches = await _collect(
        client.get_changed_repository_folders("docs", "group/repo", SINCE)
    )

    assert batches == []
    client.get_repository_tree.assert_not_called()


async def test_force_push_compares_from_the_old_tip(client: GitLabClient) -> None:
    """A force push rewrites history, but the old tip is still a valid base."""
    _mock_rest(
        client,
        [_push("2026-10-18T10:00:00Z", "C1")],
        {"C1": {"id": "C1", "parent_ids": ["P"]}},
    )
    client.compare_repository = AsyncMock(  # type: ignore[method-assign]
        return_value={"diffs": [{"new_path": "a.yaml", "deleted_file": False}]}
    )

    assert await client.changed_paths_since(
        PROJECT["path_with_namespace"], SINCE, "main"
    ) == ["a.yaml"]
    client.compare_repository.assert_awaited_once_with("group/repo", "C1", "main")


async def test_deleted_branch_needs_full_listing(client: GitLabClient) -> None:
    """Deleting a branch is a push with no new tip; the compare to it fails, so nothing is trusted."""
    deletion = {
        "created_at": "2026-10-18T10:00:00Z",
        "push_data": {
            "ref": "main",
            "ref_type": "branch",
            "action": "removed",
            "commit_from": "C1",
            "commit_to": None,
        },
    }
    _mock_rest(client, [deletion], {"C1": {"id": "C1", "parent_ids": ["P"]}})
    # GitLab answers a compare against a missing ref with a 404, which comes back as {}.
    client.compare_repository = AsyncMock(return_value={})  # type: ignore[method-assign]

    assert (
        await client.changed_paths_since(PROJECT["path_with_namespace"], SINCE, "main")
        is None
    )


def _stub_diff(
    client: GitLabClient, events: list[dict[str, Any]] | None, compare: dict[str, Any]
) -> None:
    client._push_events_since = AsyncMock(return_value=events)  # type: ignore[method-assign]
    client._push_base_sha = AsyncMock(return_value="base")  # type: ignore[method-assign]
    client.compare_repository = AsyncMock(return_value=compare)  # type: ignore[method-assign]


async def test_changed_paths_are_shared_between_lookups(
    client: GitLabClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ocean.app, "cache_provider", InMemoryCacheProvider())
    _stub_diff(
        client,
        [_push("2026-06-02T00:00:00Z", "base")],
        {"diffs": [{"new_path": "a.yaml"}]},
    )

    results = [
        await client.changed_paths_since("group/repo", SINCE, "main") for _ in range(3)
    ]

    assert results == [["a.yaml"]] * 3
    assert client._push_events_since.await_count == 1  # type: ignore[attr-defined]


async def test_bulk_push_needs_full_listing(client: GitLabClient) -> None:
    """A bulk push has ``ref: null``, so it may have hit the branch: never ``[]``."""
    bulk = {
        "created_at": "2026-10-18T11:00:00Z",
        "push_data": {"ref": None, "ref_type": None, "ref_count": 5},
    }
    _mock_rest(client, [bulk], {})
    client.compare_repository = AsyncMock()  # type: ignore[method-assign]

    result = await client.changed_paths_since("group/repo", SINCE, "main")

    assert result is None
    client.compare_repository.assert_not_awaited()


async def test_push_feed_is_shared_when_the_branch_itself_did_not_change(
    client: GitLabClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``[]`` is not cached, but a feed holding pushes to other branches is."""
    monkeypatch.setattr(ocean.app, "cache_provider", InMemoryCacheProvider())
    _mock_rest(client, [_push("2026-10-18T11:00:00Z", "C1", ref="dev")], {})

    results = [
        await client.changed_paths_since("group/repo", SINCE, "main") for _ in range(3)
    ]

    assert results == [[]] * 3
    feed_requests = [
        call
        for call in client.rest.send_api_request.await_args_list  # type: ignore[attr-defined]
        if call.args[1].endswith("/events")
    ]
    assert len(feed_requests) == 1
