"""Incremental file search: only the files the repository diff touched."""

from __future__ import annotations

import asyncio
from datetime import datetime
from functools import partial
from itertools import batched
from typing import Any
from collections.abc import AsyncIterator

from port_ocean.utils.async_iterators import (
    semaphore_async_iterator,
    stream_async_iterators_tasks,
)

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.incremental import diff
from gitlab.clients.rest_client import RestClient
from gitlab.helpers.utils import SearchQuery, changed_files


async def search_changed_files(
    client: GitLabClient,
    scope: str,
    query: SearchQuery,
    since: datetime,
    skip_parsing: bool = False,
    repositories: list[str] | None = None,
    params: dict[str, Any] | None = None,
    max_concurrent: int = 10,
) -> AsyncIterator[list[dict[str, Any]]]:
    """Files matching ``query`` that changed since ``since``, via the repository tree.

    Same projects as ``search_files_in_projects`` with the tree API, but each
    project only returns the files its diff touched.
    """
    semaphore = asyncio.BoundedSemaphore(max_concurrent)

    async for projects in client._projects_to_search(
        repositories, params, require_tree_ref=True
    ):
        tasks = [
            semaphore_async_iterator(
                semaphore,
                partial(
                    _search_changed_files_in_repository,
                    client,
                    project,
                    scope,
                    query,
                    since,
                    skip_parsing,
                ),
            )
            for project in projects
        ]
        async for batch in stream_async_iterators_tasks(*tasks):
            yield batch


async def _search_changed_files_in_repository(
    client: GitLabClient,
    project: dict[str, Any],
    scope: str,
    query: SearchQuery,
    since: datetime,
    skip_parsing: bool = False,
) -> AsyncIterator[list[dict[str, Any]]]:
    """Files in one project matching ``query`` that changed since ``since``.

    Tree API only. Falls back to the full tree search when the diff cannot
    be trusted.
    """
    branch = client._project_tree_ref(project)
    if not branch:
        return
    changed = await diff.changed_paths_since(
        client, project["path_with_namespace"], since, branch
    )
    if changed is None:
        async for files_batch in client._search_files_in_repository(
            project, scope, query, skip_parsing, should_use_tree=True
        ):
            yield files_batch
    else:
        async for files_batch in _get_files_by_path(
            client, project, changed_files(query, changed), branch, skip_parsing
        ):
            yield files_batch


async def _get_files_by_path(
    client: GitLabClient,
    project: dict[str, Any],
    file_paths: list[str],
    branch: str,
    skip_parsing: bool = False,
) -> AsyncIterator[list[dict[str, Any]]]:
    """Fetch *file_paths* from *branch*, in batches."""
    repository = project["path_with_namespace"]
    for paths_batch in batched(file_paths, RestClient.DEFAULT_PAGE_SIZE):
        files_batch = [
            {"path": path, "ref": branch, "project_id": project["id"]}
            for path in paths_batch
        ]
        processed_batch = await client._process_file_batch(
            files_batch, repository, skip_parsing
        )
        if processed_batch:
            yield processed_batch
