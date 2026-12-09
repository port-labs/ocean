import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Optional
from urllib.parse import quote

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.clients.client import JFrogClient, aql_json
from jfrog.core.exporters.abstract_exporter import AbstractJFrogExporter
from jfrog.core.options import BuildOptions
from jfrog.helpers.exceptions import JFrogApiError
from jfrog.helpers.utils import DEFAULT_BUILD_INFO_REPO

BATCH_SIZE = 100
RUN_FIELDS = ("name", "number", "started", "repo", "url", "created_by")
PROMOTION_FIELDS = (
    "status",
    "comment",
    "created",
    "created_by",
    "user",
    "build.name",
    "build.number",
    "build.repo",
)


def project_of_build_repo(build_repo: str) -> Optional[str]:
    """`payments-build-info` -> `payments`. Project keys contain no hyphen."""
    if build_repo == DEFAULT_BUILD_INFO_REPO:
        return None
    return build_repo.removesuffix("-build-info") or None


def _aql_time(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def runs_query(since: datetime, extra: Optional[dict[str, Any]] = None) -> str:
    """Runs started since ``since``. Sorted so a build's runs are next to
    each other and offset paging is stable."""
    criteria = {"started": {"$gte": _aql_time(since)}, **(extra or {})}
    return (
        f"builds.find({aql_json(criteria)}).include({aql_json(RUN_FIELDS)[1:-1]})"
        '.sort({"$asc":["repo","name","number","started"]})'
    )


def promotions_query(since: datetime, extra: Optional[dict[str, Any]] = None) -> str:
    """Promotions since ``since``, oldest first."""
    criteria = {"created": {"$gte": _aql_time(since)}, **(extra or {})}
    return (
        f"build.promotions.find({aql_json(criteria)})"
        f".include({aql_json(PROMOTION_FIELDS)[1:-1]})"
        '.sort({"$asc":["created","build.name","build.number"]})'
    )


def latest_promotions(
    promotions: list[dict[str, Any]],
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """(build-info repo, build name, build number) -> that run's most recent
    promotion."""
    # Promotion rows look like {"build.promotion.status": ..., "builds": [{
    # "build.name": ..., "build.number": ..., "build.repo": ...}]}.
    latest_promotion: dict[tuple[str, str, str], dict[str, Any]] = {}
    for promotion in sorted(
        promotions, key=lambda p: p.get("build.promotion.created", "")
    ):
        for build in promotion.get("builds", []):
            key = (
                build.get("build.repo", ""),
                build.get("build.name", ""),
                build.get("build.number", ""),
            )
            latest_promotion[key] = {
                "status": promotion.get("build.promotion.status"),
                "comment": promotion.get("build.promotion.comment"),
                "created": promotion.get("build.promotion.created"),
                "user": promotion.get("build.promotion.user"),
            }
    return latest_promotion


def to_build(
    runs: list[dict[str, Any]],
    promotions: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    """One build from all its runs. The latest run carries its most recent
    promotion, which becomes the build's status (e.g. ``released``)."""
    latest = max(runs, key=lambda run: run.get("build.started", ""))
    repo, name = latest["build.repo"], latest["build.name"]
    number = latest.get("build.number", "")
    return {
        "name": name,
        "buildRepo": repo,
        "projectKey": project_of_build_repo(repo),
        "runCount": len(runs),
        "latest": {
            "number": number,
            "started": latest.get("build.started"),
            "url": latest.get("build.url"),
            "createdBy": latest.get("build.created_by"),
            "promotion": promotions.get((repo, name, number)),
        },
    }


class BuildExporter(AbstractJFrogExporter[JFrogClient]):
    async def _promotions(
        self, since: datetime, extra: Optional[dict[str, Any]] = None
    ) -> dict[tuple[str, str, str], dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        async for page in self.client.paginate_aql(promotions_query(since, extra)):
            rows.extend(page)
        return latest_promotions(rows)

    async def _builds(
        self,
        since: datetime,
        promotions: dict[tuple[str, str, str], dict[str, Any]],
        extra: Optional[dict[str, Any]] = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Fold the sorted run stream into builds, one build at a time."""
        runs: list[dict[str, Any]] = []
        async for page in self.client.paginate_aql(runs_query(since, extra)):
            for run in page:
                if runs and (runs[0]["build.repo"], runs[0]["build.name"]) != (
                    run["build.repo"],
                    run["build.name"],
                ):
                    yield to_build(runs, promotions)
                    runs = []
                runs.append(run)
        if runs:
            yield to_build(runs, promotions)

    async def _attach_vcs(self, builds: list[dict[str, Any]]) -> None:
        """VCS revision and branch are only in the build-info JSON, so this
        reads it for the latest run of each build."""

        async def fetch(build: dict[str, Any]) -> None:
            params = {"project": build["projectKey"]} if build["projectKey"] else None
            endpoint = (
                f"artifactory/api/build/{quote(build['name'], safe='')}"
                f"/{quote(build['latest']['number'], safe='')}"
            )
            try:
                response = await self.client.send_api_request(endpoint, params=params)
            except JFrogApiError as error:
                logger.warning(
                    f"Could not read build info for {build['name']}: {error}"
                )
                return
            build["__vcs"] = ((response or {}).get("buildInfo") or {}).get("vcs", [])

        await asyncio.gather(*(fetch(build) for build in builds))

    async def get_paginated_resources(
        self, options: BuildOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        since = datetime.now(timezone.utc) - timedelta(days=options["lookback_days"])
        promotions = await self._promotions(since)
        batch: list[dict[str, Any]] = []
        async for build in self._builds(since, promotions):
            batch.append(build)
            if len(batch) == BATCH_SIZE:
                if options.get("include_vcs"):
                    await self._attach_vcs(batch)
                yield batch
                batch = []
        if batch:
            if options.get("include_vcs"):
                await self._attach_vcs(batch)
            yield batch

    async def get_single_resource(
        self, name: str, build_repo: str, options: BuildOptions
    ) -> Optional[RAW_ITEM]:
        """One build by name and build-info repo, or None if it has no runs
        left in the lookback window."""
        since = datetime.now(timezone.utc) - timedelta(days=options["lookback_days"])
        promotions = await self._promotions(
            since, {"build.name": name, "build.repo": build_repo}
        )
        criteria = {"name": name, "repo": build_repo}
        builds = [build async for build in self._builds(since, promotions, criteria)]
        if not builds:
            return None
        if options.get("include_vcs"):
            await self._attach_vcs(builds)
        return builds[0]
