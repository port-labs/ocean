from typing import Any

from loguru import logger

from github.core.exporters.ci_agent_exporter.constants import COPILOT_SETUP_STEPS_PATH
from github.core.exporters.ci_agent_exporter.copilot_profile import (
    CopilotSetupSteps,
    detect_copilot_profile,
    parse_copilot_setup_steps,
)
from github.core.exporters.ci_agent_exporter.models import (
    CiAgent,
    CiAgentRawItem,
)
from github.core.exporters.ci_agent_exporter.paths import (
    is_copilot_profile_path,
    is_workflow_path,
)
from github.core.exporters.ci_agent_exporter.workflow_agents import (
    detect_workflow_agents,
)
from github.core.exporters.file_exporter.core import RestFileExporter
from github.core.options import FileContentOptions, ListFileSearchOptions
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE


class CiAgentExporter(RestFileExporter):
    """Discovers workflow files and Copilot agent profiles and emits one entity per AI agent."""

    async def get_paginated_resources[ExporterOptionsT: list[ListFileSearchOptions]](
        self, options: ExporterOptionsT
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        # The setup file is repo-wide; look it up once across all batches.
        setup_steps_by_repo: dict[tuple[str, str, str], CopilotSetupSteps] = {}
        async for file_batch in super().get_paginated_resources(options):
            agents: list[dict[str, Any]] = []
            for file_obj in file_batch:
                repository = file_obj["repository"]
                for agent in await self._detect_agents(
                    file_obj, repository["full_name"], setup_steps_by_repo
                ):
                    agents.append(
                        CiAgentRawItem.build(
                            agent=agent,
                            repository=repository,
                            branch=file_obj["branch"],
                            organization=file_obj.get("organization"),
                        )
                    )
            if agents:
                yield agents

    async def _get_setup_steps(
        self,
        file_obj: dict[str, Any],
        cache: dict[tuple[str, str, str], CopilotSetupSteps],
    ) -> CopilotSetupSteps:
        """Fetch ``copilot-setup-steps.yml`` once per repo and branch."""
        organization = file_obj["organization"]
        repo_name = file_obj["repository"]["name"]
        branch = file_obj["branch"]
        key = (organization, repo_name, branch)
        if key not in cache:
            setup_file = await self.get_resource(
                FileContentOptions(
                    organization=organization,
                    repo_name=repo_name,
                    file_path=COPILOT_SETUP_STEPS_PATH,
                    branch=branch,
                )
            )
            cache[key] = parse_copilot_setup_steps(
                setup_file["content"] if setup_file else None
            )
        return cache[key]

    async def _detect_agents(
        self,
        file_obj: dict[str, Any],
        repo_full_name: str,
        setup_steps_by_repo: dict[tuple[str, str, str], CopilotSetupSteps],
    ) -> list[CiAgent]:
        path = file_obj["path"]
        content = file_obj.get("content")
        blob_sha = (file_obj.get("metadata") or {}).get("sha")

        if is_copilot_profile_path(path):
            profile = detect_copilot_profile(
                path=path,
                content=content,
                repo_full_name=repo_full_name,
                blob_sha=blob_sha,
                setup_steps=await self._get_setup_steps(file_obj, setup_steps_by_repo),
            )
            return [profile] if profile else []
        if is_workflow_path(path):
            return detect_workflow_agents(
                path=path,
                content=content,
                repo_full_name=repo_full_name,
                blob_sha=blob_sha,
            )
        logger.debug(f"Skipping {path}: not a workflow file or agent profile")
        return []
