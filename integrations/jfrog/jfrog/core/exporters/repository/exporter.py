from typing import Any
from urllib.parse import quote

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.core.exporters.abstract_exporter import AbstractExporter
from jfrog.core.exporters.repository.options import ListRepositoryOptions
from jfrog.helpers.constants import REMOTE_CACHE_SUFFIX
from jfrog.helpers.exceptions import JFrogPermissionError
from jfrog.helpers.utils import IgnoredError

REPOSITORIES_ENDPOINT = "artifactory/api/repositories"
REPOSITORY_ENDPOINT = "artifactory/api/repositories/{key}"
STORAGE_ENDPOINT = "artifactory/api/storageinfo"
# storageinfo reports repositories outside any project as project "default".
DEFAULT_PROJECT = "default"


def project_of(summary: dict[str, Any]) -> str | None:
    project_key = summary.get("projectKey")
    return None if not project_key or project_key == DEFAULT_PROJECT else project_key


async def repository_project(client: JFrogClient, key: str) -> str | None:
    """The project of one repository, from its configuration. None when
    the repository is outside any project or no longer exists."""
    config = await client.send_api_request(
        REPOSITORY_ENDPOINT.format(key=quote(key, safe="")),
        ignored_errors=[IgnoredError(404, f"Repository {key} no longer exists")],
    )
    return (config or {}).get("projectKey") or None


class RepositoryExporter(AbstractExporter[JFrogClient]):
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
        except JFrogPermissionError as error:
            logger.warning(
                f"{error} Repositories sync without project, file count and used space."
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

    async def _get_resources(
        self, options: ListRepositoryOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        # Not paginated: one response holds every repository.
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
