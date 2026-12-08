import asyncio
from typing import Any, Optional
from urllib.parse import quote

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.clients.client import JFrogClient, aql_json
from jfrog.core.exporters.abstract_exporter import AbstractJFrogExporter
from jfrog.core.exporters.repository_exporter import (
    REPOSITORIES_ENDPOINT as REPOSITORY_ENDPOINT,
    RepositoryExporter,
)
from jfrog.core.options import DockerTagOptions
from jfrog.helpers.exceptions import JFrogApiError
from jfrog.helpers.utils import split_image_path

XRAY_ARTIFACTS_ENDPOINT = "xray/api/v1/artifacts"
XRAY_PAGE_SIZE = 1000
PROPERTY_FIELDS = (
    "key",
    "value",
    "item.repo",
    "item.path",
    "item.name",
    "item.created",
    "item.modified",
    "item.size",
)
LABEL_PREFIX = "docker.label."
BATCH_SIZE = 500


def docker_repositories(
    index: dict[str, dict[str, Any]],
    include_remote_cache: bool,
    allowed: Optional[list[str]] = None,
) -> dict[str, dict[str, Any]]:
    """Docker repositories that hold manifests: local and federated, plus
    remote caches when asked. Virtual and remote repos hold no files."""
    types = {"LOCAL", "FEDERATED"} | ({"CACHE"} if include_remote_cache else set())
    return {
        key: repo
        for key, repo in index.items()
        if repo["packageType"] == "docker"
        and repo["type"] in types
        and (not allowed or key in allowed)
    }


def manifest_query(extra: Optional[dict[str, Any]] = None) -> str:
    """Properties of every tag manifest, one row per property.
    ``*manifest.json`` also covers multi-arch ``list.manifest.json``. The sort
    keeps offset paging stable."""
    criteria = {"item.name": {"$match": "*manifest.json"}, **(extra or {})}
    return (
        f"properties.find({aql_json(criteria)})"
        f".include({aql_json(PROPERTY_FIELDS)[1:-1]})"
        '.sort({"$asc":["item.repo","item.path","key"]})'
    )


def build_tag(
    repo: str, path: str, rows: list[dict[str, Any]], project_key: Optional[str]
) -> dict[str, Any]:
    """Fold the property rows of one tag folder into a Docker tag item."""
    item = rows[0]["items"][0]
    properties = {row["key"]: row.get("value") for row in rows}
    image, tag = split_image_path(path)
    return {
        "repo": repo,
        "path": path,
        "name": item.get("name"),
        "size": item.get("size"),
        "created": item.get("created"),
        "modified": item.get("modified"),
        "imageName": properties.get("docker.repoName") or image,
        "tag": properties.get("docker.manifest") or tag,
        "projectKey": project_key,
        "properties": properties,
        "labels": {
            key.removeprefix(LABEL_PREFIX): value
            for key, value in properties.items()
            if key.startswith(LABEL_PREFIX)
        },
    }


def xray_fields(artifact: dict[str, Any]) -> dict[str, Any]:
    return {
        "sec_issues": artifact.get("sec_issues"),
        "scans_status": artifact.get("scans_status"),
    }


async def xray_artifacts(
    client: JFrogClient, repo: str, tolerate_errors: bool = True
) -> dict[str, dict[str, Any]]:
    """Xray's scanned artifacts of a repository, with issue counts and scan
    status, keyed by ``repo/path/name``. One call per 1,000 artifacts.

    With ``tolerate_errors``, a 4xx (no Xray permission, Xray not enabled)
    is logged and the repository has no Xray data. Without it the error is
    raised, for callers where missing data would delete entities in Port.
    """
    results: dict[str, dict[str, Any]] = {}
    offset = 0
    while True:
        try:
            response = await client.send_api_request(
                XRAY_ARTIFACTS_ENDPOINT,
                params={"repo": repo, "num_of_rows": XRAY_PAGE_SIZE, "offset": offset},
            )
        except JFrogApiError as error:
            # 403: no Xray permission. 4xx: Xray is not enabled or the
            # repository is not indexed.
            if not tolerate_errors or (error.status_code and error.status_code >= 500):
                raise
            logger.warning(f"No Xray data for repository {repo}: {error}")
            return results
        for artifact in (response or {}).get("data") or []:
            results[artifact.get("repo_full_path", "")] = artifact
        # The response carries the next offset; -1 marks the last page.
        next_offset = (response or {}).get("offset", -1)
        if next_offset in (-1, None) or next_offset <= offset:
            return results
        offset = next_offset


class DockerTagExporter(AbstractJFrogExporter[JFrogClient]):
    async def _tags(
        self, repositories: dict[str, dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Fold the property stream into tags. AQL doesn't return a tag's
        rows next to each other, so rows are grouped over the whole stream."""
        rows_by_tag: dict[tuple[str, str], list[dict[str, Any]]] = {}
        async for page in self.client.paginate_aql(manifest_query()):
            for row in page:
                item = row["items"][0]
                repo, path = item["repo"], item["path"]
                # Child manifests of a multi-arch image sit in sha256:... folders.
                if repo in repositories and not path.rsplit("/", 1)[-1].startswith(
                    "sha256:"
                ):
                    rows_by_tag.setdefault((repo, path), []).append(row)
        return [
            build_tag(repo, path, rows, repositories[repo].get("projectKey"))
            for (repo, path), rows in rows_by_tag.items()
        ]

    async def get_paginated_resources(
        self, options: DockerTagOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        index = await RepositoryExporter(self.client).get_repository_index()
        repositories = docker_repositories(
            index, options["include_remote_cache"], options.get("repositories")
        )
        if not repositories:
            logger.info("No Docker repositories in scope")
            return

        names = list(repositories)
        found = await asyncio.gather(
            *(xray_artifacts(self.client, repo) for repo in names)
        )
        xray = {
            path: xray_fields(artifact)
            for artifacts in found
            for path, artifact in artifacts.items()
        }

        tags = await self._tags(repositories)
        for tag in tags:
            tag["__xray"] = xray.get(f"{tag['repo']}/{tag['path']}/{tag['name']}")
        for i in range(0, len(tags), BATCH_SIZE):
            yield tags[i : i + BATCH_SIZE]

    async def get_single_resource(self, repo: str, path: str) -> Optional[RAW_ITEM]:
        """One tag by repository and tag folder (``image/tag``), or None."""
        rows = await self.client.run_aql(
            manifest_query({"item.repo": repo, "item.path": path})
        )
        if not rows:
            return None
        config = await self.client.send_api_request(
            f"{REPOSITORY_ENDPOINT}/{quote(repo, safe='')}"
        )
        tag = build_tag(repo, path, rows, (config or {}).get("projectKey") or None)
        manifest_path = f"{repo}/{path}/{tag['name']}"
        try:
            response = await self.client.send_api_request(
                XRAY_ARTIFACTS_ENDPOINT,
                params={"repo": repo, "search": path, "num_of_rows": XRAY_PAGE_SIZE},
            )
        except JFrogApiError as error:
            logger.warning(f"No Xray data for {manifest_path}: {error}")
            response = {}
        tag["__xray"] = next(
            (
                xray_fields(artifact)
                for artifact in ((response or {}).get("data") or [])
                if artifact.get("repo_full_path") == manifest_path
            ),
            None,
        )
        return tag
