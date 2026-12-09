from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.core.exporters.abstract_exporter import AbstractExporter
from jfrog.core.exporters.artifact.options import (
    ListArtifactOptions,
    SingleArtifactOptions,
)
from jfrog.core.exporters.artifact.queries import items_query
from jfrog.core.exporters.repository.exporter import RepositoryExporter
from jfrog.helpers.utils import aql_or, chunked

# Keeps each `$or` of repository keys well under AQL's 6,000 character limit.
REPOS_PER_QUERY = 50
# Docker images are synced by the docker-tag kind. Build-info repositories
# hold build JSON, not packages; JFrog leaves them out of the repository
# list, but not every version is guaranteed to.
EXCLUDED_PACKAGE_TYPES = {"docker", "buildinfo"}


def artifact_repositories(
    index: dict[str, dict[str, Any]], allowed: list[str] | None = None
) -> list[str]:
    """Repositories that hold artifacts: an explicit list, or every local and
    federated repository except Docker and build-info ones."""
    if allowed:
        return [key for key in allowed if key in index]
    return sorted(
        key
        for key, repo in index.items()
        if repo["type"] in ("LOCAL", "FEDERATED")
        and repo["packageType"] not in EXCLUDED_PACKAGE_TYPES
    )


class ArtifactExporter(AbstractExporter[JFrogClient]):
    async def _get_resources(
        self, options: ListArtifactOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        index = await RepositoryExporter(self.client).get_repository_index()
        repositories = artifact_repositories(index, options.repositories)
        if not repositories:
            logger.info("No artifact repositories in scope")
            return
        since = datetime.now(UTC) - timedelta(days=options.modified_since_days)
        modified = {"$gt": since.strftime("%Y-%m-%dT%H:%M:%S.000Z")}
        for repos in chunked(repositories, REPOS_PER_QUERY):
            query = items_query({**aql_or("repo", repos), "modified": modified})
            async for items in self.client.paginate_aql(query):
                yield items

    async def _get_resource(self, options: SingleArtifactOptions) -> RAW_ITEM | None:
        items = await self.client.run_aql(
            items_query(
                {
                    "repo": options.repo,
                    "path": options.path or ".",
                    "name": options.name,
                }
            )
        )
        return items[0] if items else None
