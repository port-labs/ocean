from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.clients.client import JFrogClient, aql_json
from jfrog.core.exporters.abstract_exporter import AbstractJFrogExporter
from jfrog.core.exporters.repository_exporter import RepositoryExporter
from jfrog.core.options import ArtifactOptions
from jfrog.helpers.utils import aql_or, chunked

ITEM_FIELDS = (
    "repo",
    "path",
    "name",
    "size",
    "created",
    "modified",
    "created_by",
    "modified_by",
    "sha256",
    "actual_sha1",
    "actual_md5",
)
# Keeps each `$or` of repository keys well under AQL's 6,000 character limit.
REPOS_PER_QUERY = 50
# Docker images are synced by the dockerTag kind. Build-info repositories hold
# build JSON, not packages; JFrog leaves them out of the repository list, but
# not every version is guaranteed to.
EXCLUDED_PACKAGE_TYPES = {"docker", "buildinfo"}


def artifact_repositories(
    index: dict[str, dict[str, Any]], allowed: Optional[list[str]] = None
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


def items_query(criteria: dict[str, Any]) -> str:
    base = {
        "type": "file",
        # Skips package-manager metadata folders such as .npm/ and .jfrog/,
        # but keeps files at the repository root (path ".").
        "path": {"$nmatch": ".?*"},
        # Skips Docker layers, which some non-Docker repositories also hold.
        "name": {"$nmatch": "sha256__*"},
        **criteria,
    }
    return (
        f"items.find({aql_json(base)}).include({aql_json(ITEM_FIELDS)[1:-1]})"
        '.sort({"$asc":["repo","path","name"]})'
    )


class ArtifactExporter(AbstractJFrogExporter[JFrogClient]):
    async def get_paginated_resources(
        self, options: ArtifactOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        index = await RepositoryExporter(self.client).get_repository_index()
        repositories = artifact_repositories(index, options.get("repositories"))
        if not repositories:
            logger.info("No artifact repositories in scope")
            return
        since = datetime.now(timezone.utc) - timedelta(
            days=options["modified_since_days"]
        )
        modified = {"$gt": since.strftime("%Y-%m-%dT%H:%M:%S.000Z")}
        for repos in chunked(repositories, REPOS_PER_QUERY):
            query = items_query({**aql_or("repo", repos), "modified": modified})
            async for items in self.client.paginate_aql(query):
                yield items

    async def get_single_resource(
        self, repo: str, path: str, name: str
    ) -> Optional[RAW_ITEM]:
        items = await self.client.run_aql(
            items_query({"repo": repo, "path": path or ".", "name": name})
        )
        return items[0] if items else None
