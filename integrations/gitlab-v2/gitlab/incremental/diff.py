"""The repository diff behind incremental resyncs: which paths changed since a cursor.

Full-sync code stays in ``gitlab_client.py``. What each kind does with the diff lives
in ``files.py``, ``folders.py``, ``skills.py`` and ``plugins.py`` next to this file.
"""

from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx
from loguru import logger
from port_ocean.utils.cache import cache_coroutine_result
from port_ocean.utils.time import convert_str_to_utc_datetime

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.helpers.utils import (
    is_branch_push_to,
    is_bulk_push,
)


@cache_coroutine_result()
async def changed_paths_since(
    client: GitLabClient, project_path: str, since: datetime, ref: str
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
        return await _diff_paths(client, project_path, since, ref)
    except httpx.HTTPError as err:
        logger.warning(
            f"Failed to compare '{ref}' in {project_path} since {since.isoformat()}, "
            f"full listing needed: {err}"
        )
        return None


async def _diff_paths(
    client: GitLabClient, project_path: str, since: datetime, ref: str
) -> list[str] | None:
    """The compare behind ``changed_paths_since``; ``None`` when a full listing is needed."""
    events = await _push_events_since(client, project_path, since)
    if events is None:
        return None
    if any(is_bulk_push(event) for event in events):
        logger.warning(
            f"Bulk push event in {project_path} since {since.isoformat()}, full listing needed"
        )
        return None
    ref_pushes = [event for event in events if is_branch_push_to(event, ref)]
    if not ref_pushes:
        return []
    # Events come newest first, so the last one is the first push after ``since``.
    diffs = await _diffs_from_push(client, project_path, ref_pushes[-1], ref)
    if diffs is None:
        return None
    return [diff["new_path"] for diff in diffs if not diff.get("deleted_file")]


async def _diffs_from_push(
    client: GitLabClient, project_path: str, push: dict[str, Any], ref: str
) -> list[dict[str, Any]] | None:
    """The diffs from before ``push`` to the tip of ``ref``; ``None`` when they are not usable."""
    base_sha = await _push_base_sha(client, project_path, push, ref)
    if base_sha is None:
        return None
    compare = await client.compare_repository(project_path, base_sha, ref)
    diffs = compare.get("diffs")
    if (
        diffs is None
        or compare.get("compare_timeout")
        or compare.get("overflow")
        or any("new_path" not in diff for diff in diffs)
    ):
        logger.warning(f"Compare for {project_path} is not usable, full listing needed")
        return None
    return diffs


async def _push_base_sha(
    client: GitLabClient, project_path: str, push: dict[str, Any], ref: str
) -> str | None:
    """The commit the branch had before ``push``, or None when it cannot be a diff base."""
    push_data = push["push_data"]
    base_sha = push_data.get("commit_from")
    if push_data.get("action") == "created" or not base_sha:
        logger.debug(
            f"Branch '{ref}' in {project_path} was created after the compared time, full listing needed"
        )
        return None
    base = await client.rest.send_api_request(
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
    client: GitLabClient, project_path: str, since: datetime
) -> list[dict[str, Any]] | None:
    """Push events newer than ``since``, newest first, for every branch and tag.

    Pages through the events feed until an event at or before ``since`` shows up.
    Cached by project and ``since``: a project with no change on ``ref`` still shares
    the feed when it has pushes elsewhere (other branches, tags), which the cache keeps
    because the list is not empty.

    Returns None when the feed cannot be read (a 403/404 reads as empty), holds an
    event without a timestamp, or ends before reaching ``since``: pushes after
    ``since`` may then be missing, so the caller needs a full listing.
    """
    newer: list[dict[str, Any]] = []
    async for batch in client.rest.get_paginated_project_resource(
        project_path, "events", params={"action": "pushed", "sort": "desc"}
    ):
        for event in batch:
            if "created_at" not in event:
                logger.warning(f"Push event in {project_path} has no created_at")
                return None
            if convert_str_to_utc_datetime(event["created_at"]) <= since:
                return newer
            newer.append(event)
    logger.debug(
        f"Push events for {project_path} are unreadable or end before "
        f"{since.isoformat()}, full listing needed"
    )
    return None
