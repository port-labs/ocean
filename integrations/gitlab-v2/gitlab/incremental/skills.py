"""Incremental skill resync: rebuild only the skills the repository diff touched."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from collections.abc import AsyncIterator

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.incremental import diff
from gitlab.helpers.skill_folder import find_owning_skill_md_paths
from gitlab.helpers.skill_plugin import matches_skill_path
from gitlab.helpers.skill_plugin_resync import (
    build_skills,
    iter_projects,
    partition_skill_patterns,
)
from gitlab.helpers.utils import build_search_query, changed_files
from integration import GitLabSkillSelector


async def resync_skills_incremental(
    client: GitLabClient,
    selector: GitLabSkillSelector,
    project_params: dict[str, Any] | None,
    since: datetime,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Rebuild only the skills whose SKILL.md or bundle files changed since ``since``.

    build skills from SKILL.md files); the only difference is which SKILL.md
    files are fetched, decided per project by ``_skill_files_to_rebuild``.
    """
    path_entries = selector.paths
    path_globs = [entry.path for entry in path_entries]
    patterns_by_repo, unrestricted = partition_skill_patterns(path_entries)
    repos_scope = [] if unrestricted else list(patterns_by_repo.keys())
    emitted_keys: set[str] = set()

    async for projects_batch in iter_projects(client, repos_scope, project_params):
        for project in projects_batch:
            target = _skill_scan_target(client, project, unrestricted, patterns_by_repo)
            if target is None:
                continue
            patterns, ref = target
            async for files_batch in _skill_files_to_rebuild(
                client, project, ref, patterns, since, selector.include_skill_folder
            ):
                skills = await build_skills(
                    client,
                    files_batch,
                    path_globs,
                    emitted_keys,
                    selector.include_skill_folder,
                )
                if skills:
                    yield skills


def _skill_scan_target(
    client: GitLabClient,
    project: dict[str, Any],
    unrestricted: list[str],
    patterns_by_repo: dict[str, list[str]],
) -> tuple[list[str], str] | None:
    """The globs and ref to scan for ``project``, or ``None`` when there is nothing to scan."""
    repo = project["path_with_namespace"]
    patterns = list(dict.fromkeys(unrestricted + patterns_by_repo.get(repo, [])))
    ref = client._project_tree_ref(project)
    return (patterns, ref) if patterns and ref else None


async def _skill_files_to_rebuild(
    client: GitLabClient,
    project: dict[str, Any],
    ref: str,
    patterns: list[str],
    since: datetime,
    include_skill_folder: bool,
) -> AsyncIterator[list[dict[str, Any]]]:
    """SKILL.md file batches of one project that need rebuilding.

    Compares the project's ref against ``since`` and fetches only the SKILL.md
    files affected by the diff. When the compare fails or is partial there is
    no reliable diff, so it falls back to the full per-project search.
    """
    changed = await diff.changed_paths_since(
        client, project["path_with_namespace"], since, ref
    )
    if changed is None:
        async for files_batch in client.search_files_matching_patterns(
            patterns, skip_parsing=True, repositories=[project]
        ):
            yield files_batch
    else:
        files = await _fetch_changed_skill_files(
            client, project, ref, changed, patterns, include_skill_folder
        )
        if files:
            yield files


async def _fetch_changed_skill_files(
    client: GitLabClient,
    project: dict[str, Any],
    ref: str,
    changed: list[str],
    patterns: list[str],
    include_skill_folder: bool,
) -> list[dict[str, Any]]:
    """Fetch the SKILL.md files affected by ``changed``: edited ones, plus owners of changed bundle files."""
    skill_md_paths = _edited_skill_md_paths(changed, patterns)
    if include_skill_folder:
        skill_md_paths |= await find_owning_skill_md_paths(
            client, project, ref, set(changed), patterns
        )
    if not skill_md_paths:
        return []
    return await client._process_file_batch(
        [
            {"path": path, "ref": ref, "project_id": project["id"]}
            for path in sorted(skill_md_paths)
        ],
        project["path_with_namespace"],
        skip_parsing=True,
    )


def _edited_skill_md_paths(changed: list[str], patterns: list[str]) -> set[str]:
    """Changed paths that are themselves SKILL.md files matching ``patterns``."""
    return {
        path
        for pattern in patterns
        for path in changed_files(build_search_query(pattern), changed)
        if matches_skill_path(path, patterns)
    }
