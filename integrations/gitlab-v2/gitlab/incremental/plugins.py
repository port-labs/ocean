"""Incremental plugin resync: rebuild only the plugins the repository diff touched."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.incremental import diff
from gitlab.helpers.skill_plugin import PluginProvider, path_touches_plugin
from gitlab.helpers.skill_plugin_resync import iter_projects, plugins_for_projects
from integration import GitLabPluginSelector


async def resync_plugins_incremental(
    client: GitLabClient,
    selector: GitLabPluginSelector,
    project_params: dict[str, Any] | None,
    since: datetime,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Rebuild only the plugins of projects whose changes touch a plugin manifest or directory."""
    providers = selector.providers
    async for projects_batch in iter_projects(client, selector.repos, project_params):
        changed_projects = [
            project
            for project in projects_batch
            if await _plugin_changed(client, project, since, providers)
        ]
        if not changed_projects:
            continue
        batch = await plugins_for_projects(client, changed_projects, providers)
        if batch:
            yield batch


async def _plugin_changed(
    client: GitLabClient,
    project: dict[str, Any],
    since: datetime,
    providers: list[PluginProvider],
) -> bool:
    """True when the project's plugin may have changed since ``since``.

    A failed or partial compare counts as changed, so the project is rebuilt in full.
    """
    ref = client._project_tree_ref(project)
    if not ref:
        return False
    changed = await diff.changed_paths_since(
        client, project["path_with_namespace"], since, ref
    )
    return changed is None or any(
        path_touches_plugin(path, providers) for path in changed
    )
