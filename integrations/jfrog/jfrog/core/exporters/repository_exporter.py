from typing import Any, Optional

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from jfrog.clients.client import JFrogClient
from jfrog.core.exporters.abstract_exporter import AbstractJFrogExporter
from jfrog.helpers.exceptions import JFrogPermissionError
from jfrog.helpers.utils import REMOTE_CACHE_SUFFIX

REPOSITORIES_ENDPOINT = "artifactory/api/repositories"
STORAGE_ENDPOINT = "artifactory/api/storageinfo"
# storageinfo reports repositories outside any project as project "default".
DEFAULT_PROJECT = "default"


def project_of(summary: dict[str, Any]) -> Optional[str]:
    project_key = summary.get("projectKey")
    return None if not project_key or project_key == DEFAULT_PROJECT else project_key


class RepositoryExporter(AbstractJFrogExporter[JFrogClient]):
    """Repositories in two calls, joined on the repository key:

    - ``repositories``: key, type, url, description, package type;
    - ``storageinfo``: project, file count and used space.

    ``storageinfo`` needs an admin token. Without it, repositories still
    sync, without those fields. A remote repository has no storage entry of
    its own: its files and project are under its ``<key>-cache`` entry.
    """

    async def _storage(self) -> dict[str, dict[str, Any]]:
        try:
            response = await self.client.send_api_request(STORAGE_ENDPOINT)
        except JFrogPermissionError:
            logger.warning(
                "No access to storage info; repositories sync without project, "
                "file count and used space."
            )
            return {}
        return {
            summary["repoKey"]: summary
            for summary in (response or {}).get("repositoriesSummaryList", [])
        }

    async def _repositories(self) -> list[dict[str, Any]]:
        repositories = await self.client.send_api_request(REPOSITORIES_ENDPOINT) or []
        storage = await self._storage()
        for repository in repositories:
            key = repository["key"]
            summary = storage.get(key) or storage.get(f"{key}{REMOTE_CACHE_SUFFIX}")
            repository["__storage"] = summary or {}
            repository["__projectKey"] = project_of(summary or {})
        return repositories

    async def get_paginated_resources(
        self, options: Any = None
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        repositories = await self._repositories()
        if repositories:
            yield repositories

    async def get_repository_index(self) -> dict[str, dict[str, Any]]:
        """Key -> ``{type, packageType, projectKey}`` for every repository.

        Used by the other kinds to pick repositories by package type and to
        resolve a repository's project. Remote repositories also get their
        ``<key>-cache`` entry, which is where AQL finds cached files.
        """
        index: dict[str, dict[str, Any]] = {}
        for repository in await self._repositories():
            entry = {
                "type": str(repository.get("type", "")).upper(),
                "packageType": str(repository.get("packageType", "")).lower(),
                "projectKey": repository["__projectKey"],
            }
            index[repository["key"]] = entry
            if entry["type"] == "REMOTE":
                index[f"{repository['key']}{REMOTE_CACHE_SUFFIX}"] = {
                    **entry,
                    "type": "CACHE",
                }
        return index
