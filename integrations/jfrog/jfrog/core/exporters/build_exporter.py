import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import quote

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.clients.client import JFrogClient, aql_json
from jfrog.core.exporters.abstract_exporter import AbstractJFrogExporter
from jfrog.core.options import BuildOptions
from jfrog.helpers.exceptions import JFrogApiError
from jfrog.helpers.utils import DEFAULT_BUILD_INFO_REPO

# builds.find can't be offset-paged reliably (sort is not honoured on that
# domain), so runs are read in time windows instead.
WINDOW_DAYS = 30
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


def group_builds(
    runs: list[dict[str, Any]], promotions: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Group run rows into one item per (build-info repo, build name).

    The latest run carries its most recent promotion, which becomes the
    build's status (e.g. ``staged`` or ``released``).
    """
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

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for run in runs:
        grouped.setdefault((run["build.repo"], run["build.name"]), []).append(run)

    builds = []
    for (repo, name), build_runs in grouped.items():
        latest = max(build_runs, key=lambda run: run.get("build.started", ""))
        number = latest.get("build.number", "")
        builds.append(
            {
                "name": name,
                "buildRepo": repo,
                "projectKey": project_of_build_repo(repo),
                "runCount": len(build_runs),
                "latest": {
                    "number": number,
                    "started": latest.get("build.started"),
                    "url": latest.get("build.url"),
                    "createdBy": latest.get("build.created_by"),
                    "promotion": latest_promotion.get((repo, name, number)),
                },
            }
        )
    return builds


class BuildExporter(AbstractJFrogExporter[JFrogClient]):
    async def _runs(
        self, start: datetime, end: datetime, extra: Optional[dict[str, Any]] = None
    ) -> list[dict[str, Any]]:
        # AQL takes one operator per field object, so the range is an $and.
        criteria = {
            "$and": [
                {"started": {"$gte": _aql_time(start)}},
                {"started": {"$lt": _aql_time(end)}},
            ],
            **(extra or {}),
        }
        return await self.client.run_aql(
            f"builds.find({aql_json(criteria)}).include({aql_json(RUN_FIELDS)[1:-1]})"
        )

    async def _promotions(
        self, since: datetime, extra: Optional[dict[str, Any]] = None
    ) -> list[dict[str, Any]]:
        criteria = {"created": {"$gte": _aql_time(since)}, **(extra or {})}
        return await self.client.run_aql(
            f"build.promotions.find({aql_json(criteria)})"
            f".include({aql_json(PROMOTION_FIELDS)[1:-1]})"
        )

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
        now = datetime.now(timezone.utc)
        since = now - timedelta(days=options["lookback_days"])
        runs: list[dict[str, Any]] = []
        start = since
        while start < now:
            end = min(start + timedelta(days=WINDOW_DAYS), now)
            runs.extend(await self._runs(start, end))
            start = end
        promotions = await self._promotions(since)
        builds = group_builds(runs, promotions)
        logger.info(f"Grouped {len(runs)} build runs into {len(builds)} builds")

        for i in range(0, len(builds), BATCH_SIZE):
            batch = builds[i : i + BATCH_SIZE]
            if options.get("include_vcs"):
                await self._attach_vcs(batch)
            yield batch

    async def get_single_resource(
        self, name: str, build_repo: str, options: BuildOptions
    ) -> Optional[RAW_ITEM]:
        """One build by name and build-info repo, or None if it has no runs
        left in the lookback window."""
        now = datetime.now(timezone.utc)
        since = now - timedelta(days=options["lookback_days"])
        criteria = {"name": name, "repo": build_repo}
        runs = await self._runs(since, now + timedelta(minutes=1), criteria)
        if not runs:
            return None
        promotions = await self._promotions(
            since, {"build.name": name, "build.repo": build_repo}
        )
        builds = group_builds(runs, promotions)
        if options.get("include_vcs"):
            await self._attach_vcs(builds)
        return builds[0]
