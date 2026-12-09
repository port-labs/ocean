from typing import Any
from urllib.parse import quote

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.clients.client import JFrogClient, aql_json
from jfrog.core.exporters.abstract_exporter import AbstractJFrogExporter
from jfrog.core.exporters.repository_exporter import (
    REPOSITORIES_ENDPOINT as REPOSITORY_ENDPOINT,
)
from jfrog.core.exporters.repository_exporter import (
    RepositoryExporter,
)
from jfrog.core.options import DockerTagOptions
from jfrog.helpers.exceptions import JFrogApiError
from jfrog.helpers.utils import chunked, is_tag_folder, split_image_path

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
    allowed: list[str] | None = None,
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


def manifest_query(extra: dict[str, Any]) -> str:
    """Properties of the tag manifests matching ``extra``, one row per
    property. ``*manifest.json`` also covers multi-arch ``list.manifest.json``.
    The sort keeps offset paging stable."""
    criteria = {"item.name": {"$match": "*manifest.json"}, **extra}
    return (
        f"properties.find({aql_json(criteria)})"
        f".include({aql_json(PROPERTY_FIELDS)[1:-1]})"
        '.sort({"$asc":["item.repo","item.path","key"]})'
    )


def build_tag(
    repo: str, path: str, rows: list[dict[str, Any]], project_key: str | None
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
    client: JFrogClient,
    repo: str,
    tolerate_errors: bool = True,
    search: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Xray's scanned artifacts of a repository, with issue counts and scan
    status, keyed by ``repo/path/name``. One call per 1,000 artifacts.
    ``search`` narrows the list to paths containing it.

    With ``tolerate_errors``, a 4xx (no Xray permission, Xray not enabled)
    is logged and the repository has no Xray data. Without it the error is
    raised, for callers where missing data would delete entities in Port.
    """
    params: dict[str, Any] = {"repo": repo, "num_of_rows": XRAY_PAGE_SIZE}
    if search:
        params["search"] = search
    results: dict[str, dict[str, Any]] = {}
    offset = 0
    while True:
        try:
            response = await client.send_api_request(
                XRAY_ARTIFACTS_ENDPOINT, params={**params, "offset": offset}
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
    async def _tags(self, repo: str, project_key: str | None) -> list[dict[str, Any]]:
        """A repository's tags, folded from its property rows."""
        rows_by_tag: dict[str, list[dict[str, Any]]] = {}
        async for page in self.client.paginate_aql(manifest_query({"item.repo": repo})):
            for row in page:
                path = row["items"][0]["path"]
                # Child manifests of a multi-arch image are not tags.
                if is_tag_folder(path):
                    rows_by_tag.setdefault(path, []).append(row)
        return [
            build_tag(repo, path, rows, project_key)
            for path, rows in rows_by_tag.items()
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

        # One repository at a time, so memory holds one repository's tags.
        for repo, repository in repositories.items():
            xray = await xray_artifacts(self.client, repo)
            tags = await self._tags(repo, repository.get("projectKey"))
            for tag in tags:
                artifact = xray.get(f"{repo}/{tag['path']}/{tag['name']}")
                tag["__xray"] = xray_fields(artifact) if artifact else None
            for batch in chunked(tags, BATCH_SIZE):
                yield batch

    async def get_single_resource(self, repo: str, path: str) -> RAW_ITEM | None:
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
        # `search` narrows Xray's list to this tag's files.
        xray = await xray_artifacts(self.client, repo, search=path)
        artifact = xray.get(f"{repo}/{path}/{tag['name']}")
        tag["__xray"] = xray_fields(artifact) if artifact else None
        return tag
