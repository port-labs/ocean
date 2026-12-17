from typing import Any

from loguru import logger

from github.core.exporters.ci_agent_exporter.copilot_profile import (
    detect_copilot_profile,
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
from github.core.options import ListFileSearchOptions
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE


class CiAgentExporter(RestFileExporter):
    """Discovers workflow files and Copilot agent profiles and emits one entity per AI agent.

    Flow: the file search (``DEFAULT_CI_AGENT_PATHS``) returns candidate files
    with their content -> each file is routed by path to the workflow detector
    or the Copilot profile detector -> every detected ``CiAgent`` becomes one
    raw item. Files that do not define an agent produce nothing.

    Cases worth verifying end to end:
      * a workflow with one agent step, and one with several agent jobs
      * a workflow that runs no agent (must be ignored)
      * an unparseable workflow that still references an agent (``unconfirmed``)
      * a Copilot profile, a plain markdown file in ``agents/`` (ignored), and a
        profile with broken frontmatter (``unconfirmed``)
      * the same repo name in two organizations (identifiers must stay distinct)
    """

    async def get_paginated_resources[ExporterOptionsT: list[ListFileSearchOptions]](
        self, options: ExporterOptionsT
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        total = 0
        async for file_batch in super().get_paginated_resources(options):
            agents: list[dict[str, Any]] = []
            for file_obj in file_batch:
                repository = file_obj["repository"]
                for agent in self._detect_agents(file_obj, repository["full_name"]):
                    agents.append(
                        CiAgentRawItem.build(
                            agent=agent,
                            repository=repository,
                            branch=file_obj["branch"],
                            organization=file_obj.get("organization"),
                        )
                    )
            if agents:
                total += len(agents)
                yield agents
        logger.info(f"ci-agent discovery finished: {total} agent(s) found")

    @staticmethod
    def _detect_agents(file_obj: dict[str, Any], repo_full_name: str) -> list[CiAgent]:
        path = file_obj["path"]
        content = file_obj.get("content")
        blob_sha = (file_obj.get("metadata") or {}).get("sha")

        if is_copilot_profile_path(path):
            profile = detect_copilot_profile(
                path=path,
                content=content,
                repo_full_name=repo_full_name,
                blob_sha=blob_sha,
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
