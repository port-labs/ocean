import asyncio
from typing import Any, cast

import httpx
from loguru import logger

from port_ocean.core.incremental.strategies import ServerSideTimestampStrategy
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.abstract_exporter import AbstractGithubExporter
from github.core.exporters.ci_agent_exporter import CiAgentExporter
from github.core.exporters.ci_agent_exporter.paths import is_workflow_path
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
    def __init__(self, client: GithubRestClient) -> None:
        super().__init__(client)
        self._ci_agent_exporter = CiAgentExporter(client)
        # Many runs share a workflow file and commit, and are enriched concurrently.
        self._agent_ids: dict[
            tuple[str, str, str, str], asyncio.Task[list[str] | None]
        ] = {}
        self._file_cache: dict[tuple[str, str, str, str], str | None] = {}

    async def _attach_ci_agents(
        self, workflow_run: dict[str, Any], organization: str, repo_name: str
    ) -> dict[str, Any]:
        """Add ``__ci_agent_external_ids``, or nothing when it cannot be told."""
        path = workflow_run["path"].split("@")[0]
        ref = workflow_run["head_sha"]
        # pull_request_target runs the default branch's file, not the one at head_sha.
        if workflow_run.get("event") == "pull_request_target" or not is_workflow_path(
            path
        ):
            return workflow_run

        key = (organization, repo_name, ref, path)
        if key not in self._agent_ids:
            self._agent_ids[key] = asyncio.create_task(
                self._ci_agent_exporter.get_workflow_agent_ids(
                    organization=organization,
                    repo_name=repo_name,
                    repo_full_name=workflow_run["repository"]["full_name"],
                    path=path,
                    ref=ref,
                    file_cache=self._file_cache,
                )
            )
        try:
            agent_ids = await self._agent_ids[key]
        except (httpx.HTTPError, UnicodeDecodeError):
            # Let a later run of the same file and commit try again.
            self._agent_ids.pop(key, None)
            logger.warning(
                f"Failed to read {path} at {ref} in {repo_name} from {organization}; "
                f"syncing run {workflow_run['id']} without __ci_agent_external_ids",
                exc_info=True,
            )
            return workflow_run

        if agent_ids is None:
            return workflow_run
        return {**workflow_run, "__ci_agent_external_ids": agent_ids}

    async def _enrich_run(
        self,
        workflow_run: dict[str, Any],
        organization: str,
        repo_name: str,
        include_jobs: bool,
        include_ci_agents: bool,
    ) -> dict[str, Any]:
        if include_jobs:
            workflow_run = await self._attach_jobs(
                workflow_run, organization, repo_name
            )
        if include_ci_agents:
            workflow_run = await self._attach_ci_agents(
                workflow_run, organization, repo_name
            )
        return workflow_run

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
        return await self._enrich_run(
            workflow_run,
            organization,
            repo_name,
            bool(options.get("include_jobs")),
            bool(options.get("include_ci_agents")),
        )

    async def get_paginated_resources[ExporterOptionsT: ListWorkflowRunOptions](
        self, options: ExporterOptionsT
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        """Get all workflows in repository with pagination."""
        repo_name = options["repo_name"]
        _, organization, params = parse_github_options(dict(options))
        workflow_id = params.pop("workflow_id")
        max_runs = params.pop("max_runs")
        incremental_active = bool(params.pop("incremental_active", False))
        include_jobs = bool(params.pop("include_jobs", False))
        include_ci_agents = bool(params.pop("include_ci_agents", False))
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
                    enrich_with_repository(workflow_run, repo_name),
                    organization,
                )
                for workflow_run in workflow_runs
            ]
            if include_jobs or include_ci_agents:
                batch = await asyncio.gather(
                    *(
                        self._enrich_run(
                            workflow_run,
                            organization,
                            repo_name,
                            include_jobs,
                            include_ci_agents,
                        )
                        for workflow_run in batch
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
