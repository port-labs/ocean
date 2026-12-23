import asyncio
from typing import Any, cast

import httpx
from loguru import logger

from port_ocean.core.incremental.strategies import ServerSideTimestampStrategy
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.abstract_exporter import AbstractGithubExporter
from github.core.options import ListWorkflowRunOptions, SingleWorkflowRunOptions
from github.helpers.utils import (
    enrich_with_organization,
    enrich_with_repository,
    parse_github_options,
)

WORKFLOW_RUN_INCREMENTAL = ServerSideTimestampStrategy(
    param_key="created",
    date_format="%Y-%m-%dT%H:%M:%SZ",
    value_prefix=">=",
)


def build_workflow_run_params(options: ListWorkflowRunOptions) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if status := options.get("status"):
        params["status"] = status
    if created := options.get("created"):
        params["created"] = created
    return params


class RestWorkflowRunExporter(AbstractGithubExporter[GithubRestClient]):
    async def _attach_jobs(
        self, workflow_run: dict[str, Any], organization: str, repo_name: str
    ) -> dict[str, Any]:
        run_id = workflow_run["id"]
        endpoint = f"{self.client.base_url}/repos/{organization}/{repo_name}/actions/runs/{run_id}/jobs"
        jobs: list[dict[str, Any]] = []
        try:
            async for page in self.client.send_paginated_request(
                endpoint, ignore_default_errors=False
            ):
                jobs.extend(cast(dict[str, Any], page)["jobs"])
        except httpx.HTTPError:
            logger.warning(
                f"Failed to fetch the jobs of workflow run {run_id} in {repo_name} "
                f"from {organization}; syncing the run without __jobs",
                exc_info=True,
            )
            return workflow_run
        logger.debug(
            f"Fetched {len(jobs)} jobs of workflow run {run_id} in {repo_name} "
            f"from {organization}"
        )
        return {**workflow_run, "__jobs": jobs}

    async def get_resource[ExporterOptionsT: SingleWorkflowRunOptions](
        self, options: ExporterOptionsT
    ) -> RAW_ITEM | None:
        organization = options["organization"]
        repo_name = options["repo_name"]
        run_id = options["run_id"]
        endpoint = f"{self.client.base_url}/repos/{organization}/{repo_name}/actions/runs/{run_id}"
        response = await self.client.send_api_request(endpoint)
        if not response:
            logger.warning(
                f"No workflow run found with id: {run_id} in {repo_name} from {organization}"
            )
            return None

        logger.info(
            f"Fetched workflow run {run_id} from {repo_name} from {organization}"
        )

        workflow_run = enrich_with_organization(
            enrich_with_repository(response, repo_name), organization
        )
        if options.get("include_jobs"):
            return await self._attach_jobs(workflow_run, organization, repo_name)
        return workflow_run

    async def get_paginated_resources[ExporterOptionsT: ListWorkflowRunOptions](
        self, options: ExporterOptionsT
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        """Get all workflows in repository with pagination."""
        repo_name, organization, params = parse_github_options(dict(options))
        workflow_id = params.pop("workflow_id")
        max_runs = params.pop("max_runs")
        incremental_active = bool(params.pop("incremental_active", False))
        include_jobs = bool(params.pop("include_jobs", False))
        request_params = build_workflow_run_params(cast(ListWorkflowRunOptions, params))

        url = f"{self.client.base_url}/repos/{organization}/{repo_name}/actions/workflows/{workflow_id}/runs"
        fetched_batch = 0

        async for workflows in self.client.send_paginated_request(url, request_params):
            workflow_batch = cast(dict[str, Any], workflows)
            workflow_runs = workflow_batch["workflow_runs"]

            logger.info(
                f"Fetched batch of {len(workflow_runs)} workflow runs from {repo_name} "
                f"for workflow {workflow_id} from {organization}"
            )
            batch = [
                enrich_with_organization(
                    enrich_with_repository(workflow_run, cast(str, repo_name)),
                    organization,
                )
                for workflow_run in workflow_runs
            ]
            if include_jobs:
                batch = list(
                    await asyncio.gather(
                        *(
                            self._attach_jobs(
                                workflow_run, organization, cast(str, repo_name)
                            )
                            for workflow_run in batch
                        )
                    )
                )
            yield batch

            fetched_batch = fetched_batch + len(workflow_runs)
            if (
                not incremental_active
                and max_runs is not None
                and fetched_batch >= max_runs
            ):
                logger.info(
                    f"Reached maximum limit of {max_runs} workflow runs"
                    f"for workflow {workflow_id} in {repo_name} from {organization}"
                )
                return
