"""Incremental reads for ``GitLabClient``: what changed since a cursor, and the files and folders it touched.

Full-sync code stays in ``gitlab_client.py``; everything that reads a diff lives here.
"""

import asyncio
from datetime import datetime
from functools import partial
from itertools import batched
from typing import TYPE_CHECKING, Any, AsyncIterator, Optional
from urllib.parse import quote

import httpx
from loguru import logger
from port_ocean.utils.async_iterators import (
    semaphore_async_iterator,
    stream_async_iterators_tasks,
)
from port_ocean.utils.cache import cache_coroutine_result
from port_ocean.utils.time import convert_str_to_utc_datetime

from gitlab.clients.rest_client import RestClient
from gitlab.helpers.utils import (
    SearchQuery,
    changed_files,
    changed_folders,
    is_branch_push_to,
    is_bulk_push,
    parent_dir,
)


class IncrementalClientMixin:
    """The changed-since methods of ``GitLabClient``."""

    if TYPE_CHECKING:
        # What this mixin needs from ``GitLabClient``; declared for the type checker only.
        rest: RestClient

        async def compare_repository(
            self, project_path: str | int, from_sha: str, to_sha: str
        ) -> dict[str, Any]: ...

        def get_repository_tree(
            self,
            project: dict[str, Any],
            path: str,
            ref: str = "main",
            *,
            recursive: bool | None = None,
        ) -> AsyncIterator[list[dict[str, Any]]]: ...

        @staticmethod
        def _project_tree_ref(project: dict[str, Any]) -> str | None: ...

        async def _project_and_branch(
            self, repository: str, branch: Optional[str]
        ) -> tuple[dict[str, Any], str] | None: ...

        def _list_folders(
            self, project: dict[str, Any], path: str, branch: str
        ) -> AsyncIterator[list[dict[str, Any]]]: ...

        def _projects_to_search(
            self,
            repositories: list[str] | None,
            params: Optional[dict[str, Any]],
            *,
            require_tree_ref: bool,
        ) -> AsyncIterator[list[dict[str, Any]]]: ...

        def _search_files_in_repository(
            self,
            project: dict[str, Any],
            scope: str,
            query: SearchQuery,
            skip_parsing: bool = False,
            should_use_tree: bool = False,
        ) -> AsyncIterator[list[dict[str, Any]]]: ...

        async def _process_file_batch(
            self,
            batch: list[dict[str, Any]],
            context: str,
            skip_parsing: bool = False,
        ) -> list[dict[str, Any]]: ...

    @cache_coroutine_result()
    async def changed_paths_since(
        self, project_path: str, since: datetime, ref: str
    ) -> list[str] | None:
        """Paths changed on ``ref`` since ``since``; ``None`` when a full listing is needed.

        The base is the branch tip before the first push to ``ref`` after ``since``, taken
        from the push event. No push to ``ref`` after ``since`` means nothing changed. A full
        listing is needed when the push feed does not reach back to ``since``, it holds a
        bulk push (no ref, so it may have hit ``ref``), the base is a root commit or
        unreadable, GitLab reports a compare timeout or overflow, or an API call fails.

        Cached by project, ``since`` and ``ref``, so kinds and selectors that diff the same
        project (files, folders, skills, plugins) share one set of API calls.
        """
        try:
            return await self._diff_paths(project_path, since, ref)
        except httpx.HTTPError as err:
            logger.warning(
                f"Failed to compare '{ref}' in {project_path} since {since.isoformat()}, "
                f"full listing needed: {err}"
            )
            return None

    async def _diff_paths(
        self, project_path: str, since: datetime, ref: str
    ) -> list[str] | None:
        """The compare behind ``changed_paths_since``; ``None`` when a full listing is needed."""
        events = await self._push_events_since(project_path, since)
        if events is None:
            return None
        if any(is_bulk_push(event) for event in events):
            # A bulk push has no ref, so it may have hit ``ref``; we cannot tell.
            logger.warning(
                f"Bulk push event in {project_path} since {since.isoformat()}, full listing needed"
            )
            return None
        ref_pushes = [event for event in events if is_branch_push_to(event, ref)]
        if not ref_pushes:
            return []
        # Events come newest first, so the last one is the first push after ``since``.
        base_sha = await self._push_base_sha(project_path, ref_pushes[-1], ref)
        if base_sha is None:
            return None
        compare = await self.compare_repository(project_path, base_sha, ref)
        # An unreadable project comes back as {} (no "diffs"); a timeout or overflow
        # means the diff is partial. Neither is "nothing changed".
        if (
            "diffs" not in compare
            or compare.get("compare_timeout")
            or compare.get("overflow")
        ):
            logger.warning(
                f"Compare for {project_path} is not usable, full listing needed"
            )
            return None
        return [
            diff["new_path"]
            for diff in compare["diffs"]
            if not diff.get("deleted_file")
        ]

    async def _push_base_sha(
        self, project_path: str, push: dict[str, Any], ref: str
    ) -> str | None:
        """The commit the branch had before ``push``, or None when it cannot be a diff base."""
        push_data = push["push_data"]
        base_sha = push_data.get("commit_from")
        if push_data.get("action") == "created" or not base_sha:
            logger.debug(
                f"Branch '{ref}' in {project_path} was created after the compared time, full listing needed"
            )
            return None
        base = await self.rest.send_api_request(
            "GET",
            f"projects/{quote(project_path, safe='')}/repository/commits/{base_sha}",
        )
        # Unreadable ({}), or a root commit with no parent, cannot be a diff base.
        if not base or not base.get("parent_ids"):
            logger.warning(
                f"Base commit {base_sha} in {project_path} is not usable, full listing needed"
            )
            return None
        return base_sha

    @cache_coroutine_result()
    async def _push_events_since(
        self, project_path: str, since: datetime
    ) -> list[dict[str, Any]] | None:
        """Push events newer than ``since``, newest first, for every branch and tag.

        Pages through the events feed until an event at or before ``since`` shows up.
        Cached by project and ``since``: a project with no change on ``ref`` still shares
        the feed when it has pushes elsewhere (other branches, tags), which the cache keeps
        because the list is not empty.

        Returns None, with a warning, when the feed cannot be read (a 403/404 comes back
        as ``{}``) or ends before reaching ``since``: pushes after ``since`` may then be
        missing, so the caller needs a full listing.
        """
        encoded_path = quote(project_path, safe="")
        page_size = RestClient.DEFAULT_PAGE_SIZE
        newer: list[dict[str, Any]] = []
        page = 1
        while True:
            events = await self.rest.send_api_request(
                "GET",
                f"projects/{encoded_path}/events",
                params={"action": "pushed", "per_page": page_size, "page": page},
            )
            if not isinstance(events, list):
                logger.warning(
                    f"Push events for {project_path} are not readable, full listing needed"
                )
                return None
            for event in events:
                if convert_str_to_utc_datetime(event["created_at"]) <= since:
                    return newer
                newer.append(event)
            if len(events) < page_size:
                logger.debug(
                    f"Push events for {project_path} end before {since.isoformat()}, full listing needed"
                )
                return None
            page += 1

    # --- Files ---

    async def search_changed_files(
        self,
        scope: str,
        query: SearchQuery,
        since: datetime,
        skip_parsing: bool = False,
        repositories: list[str] | None = None,
        params: Optional[dict[str, Any]] = None,
        max_concurrent: int = 10,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Files matching ``query`` that changed since ``since``, via the repository tree.

        Same projects as ``search_files_in_projects`` with the tree API, but each
        project only returns the files its diff touched.
        """
        semaphore = asyncio.BoundedSemaphore(max_concurrent)

        async for projects in self._projects_to_search(
            repositories, params, require_tree_ref=True
        ):
            tasks = [
                semaphore_async_iterator(
                    semaphore,
                    partial(
                        self._search_changed_files_in_repository,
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
        self,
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
        branch = self._project_tree_ref(project)
        if not branch:
            return
        changed = await self.changed_paths_since(
            project["path_with_namespace"], since, branch
        )
        if changed is None:
            async for files_batch in self._search_files_in_repository(
                project, scope, query, skip_parsing, should_use_tree=True
            ):
                yield files_batch
        else:
            async for files_batch in self._get_files_by_path(
                project, changed_files(query, changed), branch, skip_parsing
            ):
                yield files_batch

    async def _get_files_by_path(
        self,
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
            processed_batch = await self._process_file_batch(
                files_batch, repository, skip_parsing
            )
            if processed_batch:
                yield processed_batch

    async def get_changed_repository_folders(
        self,
        path: str,
        repository: str,
        since: datetime,
        branch: Optional[str] = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Folders under ``path`` that contain a change since ``since``.

        Falls back to the full listing when the diff cannot be trusted.
        """
        project_and_branch = await self._project_and_branch(repository, branch)
        if project_and_branch is None:
            return
        project, effective_branch = project_and_branch
        changed = await self.changed_paths_since(
            project["path_with_namespace"], since, effective_branch
        )
        folders = (
            self._list_folders(project, path, effective_branch)
            if changed is None
            else self._get_folders_by_path(
                project, changed_folders(path, changed), effective_branch
            )
        )
        async for folders_batch in folders:
            yield folders_batch

    async def _get_folders_by_path(
        self,
        project: dict[str, Any],
        folder_paths: set[str],
        branch: str,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch the tree entries of *folder_paths*, listing each parent directory once.

        The parent listings run together; one batch is yielded per parent.
        """
        parent_folders = sorted({parent_dir(folder) for folder in folder_paths})
        folders_by_parent = await asyncio.gather(
            *(
                self._get_folders_in_parent(project, parent, folder_paths, branch)
                for parent in parent_folders
            )
        )
        for folders_batch in folders_by_parent:
            if folders_batch:
                yield folders_batch

    async def _get_folders_in_parent(
        self,
        project: dict[str, Any],
        parent: str,
        folder_paths: set[str],
        branch: str,
    ) -> list[dict[str, Any]]:
        """The entries of *folder_paths* found by listing the directory *parent*."""
        folders: list[dict[str, Any]] = []
        async for items_batch in self.get_repository_tree(
            project, parent, branch, recursive=False
        ):
            folders.extend(
                {"folder": item, "repo": project, "__branch": branch}
                for item in items_batch
                if item.get("type") == "tree" and item.get("path") in folder_paths
            )
        return folders
