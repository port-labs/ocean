from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.core.exporters.abstract_exporter import AbstractExporter
from jfrog.core.exporters.build.enrichers import VcsEnricher
from jfrog.core.exporters.build.options import ListBuildOptions, SingleBuildOptions
from jfrog.core.exporters.build.queries import promotions_query, runs_query
from jfrog.helpers.constants import DEFAULT_BUILD_INFO_REPO

BATCH_SIZE = 100

Promotions = dict[tuple[str, str, str], dict[str, Any]]


def project_of_build_repo(build_repo: str) -> str | None:
    """`payments-build-info` -> `payments`. Project keys contain no hyphen."""
    if build_repo == DEFAULT_BUILD_INFO_REPO:
        return None
    return build_repo.removesuffix("-build-info") or None


def latest_promotions(promotions: list[dict[str, Any]]) -> Promotions:
    """(build-info repo, build name, build number) -> that run's most recent
    promotion."""
    # Promotion rows look like {"build.promotion.status": ..., "builds": [{
    # "build.name": ..., "build.number": ..., "build.repo": ...}]}.
    latest_promotion: Promotions = {}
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


def to_build(runs: list[dict[str, Any]], promotions: Promotions) -> dict[str, Any]:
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


class BuildExporter(AbstractExporter[JFrogClient]):
    enrichers = {"vcs": VcsEnricher}

    async def _promotions(
        self, since: datetime, extra: dict[str, Any] | None = None
    ) -> Promotions:
        rows: list[dict[str, Any]] = []
        async for page in self.client.paginate_aql(promotions_query(since, extra)):
            rows.extend(page)
        return latest_promotions(rows)

    async def _builds(
        self,
        since: datetime,
        promotions: Promotions,
        extra: dict[str, Any] | None = None,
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

    async def _get_resources(
        self, options: ListBuildOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        since = datetime.now(UTC) - timedelta(days=options.lookback_days)
        promotions = await self._promotions(since)
        batch: list[dict[str, Any]] = []
        async for build in self._builds(since, promotions):
            batch.append(build)
            if len(batch) == BATCH_SIZE:
                yield batch
                batch = []
        if batch:
            yield batch

    async def _get_resource(self, options: SingleBuildOptions) -> RAW_ITEM | None:
        """One build by name and build-info repo, or None if it has no runs
        left in the lookback window."""
        since = datetime.now(UTC) - timedelta(days=options.lookback_days)
        promotions = await self._promotions(
            since, {"build.name": options.name, "build.repo": options.build_repo}
        )
        criteria = {"name": options.name, "repo": options.build_repo}
        builds = [build async for build in self._builds(since, promotions, criteria)]
        return builds[0] if builds else None
