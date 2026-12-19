"""Incremental folder listing: only the folders the repository diff touched."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from collections.abc import AsyncIterator

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.incremental import diff
from gitlab.helpers.utils import changed_folders, parent_dir


async def get_changed_repository_folders(
    client: GitLabClient,
    path: str,
    repository: str,
    since: datetime,
    branch: str | None = None,
) -> AsyncIterator[list[dict[str, Any]]]:
    """Folders under ``path`` that contain a change since ``since``.

    Falls back to the full listing when the diff cannot be trusted.
    """
    project_and_branch = await client._project_and_branch(repository, branch)
    if project_and_branch is None:
        return
    project, effective_branch = project_and_branch
    changed = await diff.changed_paths_since(
        client, project["path_with_namespace"], since, effective_branch
    )
    folders = (
        client._list_folders(project, path, effective_branch)
        if changed is None
        else _get_folders_by_path(
            client, project, changed_folders(path, changed), effective_branch
        )
    )
    async for folders_batch in folders:
        yield folders_batch


async def _get_folders_by_path(
    client: GitLabClient,
    project: dict[str, Any],
    folder_paths: set[str],
    branch: str,
) -> AsyncIterator[list[dict[str, Any]]]:
    """Fetch the tree entries of *folder_paths*, listing each parent directory once.

    One batch is yielded per parent.
    """
    for parent in sorted({parent_dir(folder) for folder in folder_paths}):
        folders_batch = await _get_folders_in_parent(
            client, project, parent, folder_paths, branch
        )
        if folders_batch:
            yield folders_batch


async def _get_folders_in_parent(
    client: GitLabClient,
    project: dict[str, Any],
    parent: str,
    folder_paths: set[str],
    branch: str,
) -> list[dict[str, Any]]:
    """The entries of *folder_paths* found by listing the directory *parent*."""
    folders: list[dict[str, Any]] = []
    async for items_batch in client.get_repository_tree(
        project, parent, branch, recursive=False
    ):
        folders.extend(
            {"folder": item, "repo": project, "__branch": branch}
            for item in items_batch
            if item.get("type") == "tree" and item.get("path") in folder_paths
        )
    return folders
