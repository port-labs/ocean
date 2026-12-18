import asyncio
from typing import Any, cast

from loguru import logger

from github.core.exporters.ci_agent_exporter.constants import COPILOT_SETUP_STEPS_PATH
from github.core.exporters.ci_agent_exporter.copilot_profile import (
    detect_copilot_profile,
    parse_copilot_setup_steps,
)
from github.core.exporters.ci_agent_exporter.models import (
    CiAgent,
    CiAgentRawItem,
    CopilotSetupSteps,
)
from github.core.exporters.ci_agent_exporter.paths import (
    is_copilot_profile_path,
    is_workflow_path,
)
from github.core.exporters.ci_agent_exporter.workflow_agents import (
    detect_workflow_agents,
    related_file_requests,
)
from github.core.exporters.file_exporter.core import RestFileExporter
from github.core.exporters.file_exporter.utils import FileObject
from github.core.options import FileContentOptions, ListFileSearchOptions
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE


class CiAgentExporter(RestFileExporter):
    """Discovers workflow files and Copilot agent profiles and emits one entity per AI agent.

    Flow: the file search (``DEFAULT_CI_AGENT_PATHS``) returns candidate files
    with their content -> each file is routed by path to the workflow detector
    or the Copilot profile detector -> every detected ``CiAgent`` becomes one
    raw item. Files that do not define an agent produce nothing.

    Some workflows need a second file to be recognised: the script a job runs
    (agent SDK), the ``action.yml`` of a local action, or the Markdown source
    of a gh-aw lock file. Those are fetched from the same branch, once per
    repo, branch and path.

    Cases worth verifying end to end:
      * a workflow with one agent step, and one with several agent jobs
      * a workflow that runs no agent (must be ignored)
      * an unparseable workflow that still references an agent (``unconfirmed``)
      * a Copilot profile, a plain markdown file in ``agents/`` (ignored), and a
        profile with broken frontmatter (``unconfirmed``)
      * the same repo name in two organizations (identifiers must stay distinct)
      * a job running a script: agent only when the script imports an agent SDK
      * a gh-aw lock file with and without its Markdown source
    """

    async def get_paginated_resources[ExporterOptionsT: list[ListFileSearchOptions]](
        self, options: ExporterOptionsT
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        # Copilot reads setup steps only from the default branch; cache per repo.
        setup_steps_by_repo: dict[tuple[str, str], CopilotSetupSteps] = {}
        file_cache: dict[tuple[str, str, str, str], str | None] = {}
        total = 0
        async for file_batch in super().get_paginated_resources(options):
            agents: list[dict[str, Any]] = []
            for file_obj in cast(list[FileObject], file_batch):
                repository = file_obj["repository"]
                for agent in await self._detect_agents(
                    file_obj,
                    repository["full_name"],
                    setup_steps_by_repo,
                    file_cache,
                ):
                    agents.append(
                        CiAgentRawItem.build(
                            agent=agent,
                            repository=repository,
                            branch=file_obj["branch"],
                            organization=file_obj["organization"],
                        )
                    )
            if agents:
                total += len(agents)
                yield agents
        logger.info(f"ci-agent discovery finished: {total} agent(s) found")

    async def _get_setup_steps(
        self,
        file_obj: FileObject,
        cache: dict[tuple[str, str], CopilotSetupSteps],
    ) -> CopilotSetupSteps:
        """Fetch ``copilot-setup-steps.yml`` once per repo from its default branch.

        GitHub applies this workflow only from the repository default branch,
        regardless of which branch agent profiles were synced from.
        """
        organization = file_obj["organization"]
        repo_name = file_obj["repository"]["name"]
        default_branch = file_obj["repository"]["default_branch"]
        key = (organization, repo_name)
        if key not in cache:
            setup_file = await self.get_resource(
                FileContentOptions(
                    organization=organization,
                    repo_name=repo_name,
                    file_path=COPILOT_SETUP_STEPS_PATH,
                    branch=default_branch,
                )
            )
            cache[key] = parse_copilot_setup_steps(
                setup_file["content"] if setup_file else None
            )
        return cache[key]

    async def _fetch_text(
        self,
        file_obj: FileObject,
        path: str,
        cache: dict[tuple[str, str, str, str], str | None],
    ) -> str | None:
        """Text of another file on the branch being synced, or None if missing."""
        key = (
            file_obj["organization"],
            file_obj["repository"]["name"],
            file_obj["branch"],
            path,
        )
        if key not in cache:
            try:
                related = await self.get_resource(
                    FileContentOptions(
                        organization=key[0],
                        repo_name=key[1],
                        file_path=path,
                        branch=key[2],
                    )
                )
            except Exception as exc:
                # A file we cannot read is not a signal; it must not stop the
                # resync of every other agent.
                logger.warning(
                    f"Could not fetch {path} from {key[1]}@{key[2]} "
                    f"in {key[0]} for ci-agent detection: {exc}"
                )
                related = None
            content = related.get("content") if related else None
            cache[key] = content if isinstance(content, str) else None
        return cache[key]

    async def _related_files(
        self,
        file_obj: FileObject,
        content: Any,
        cache: dict[tuple[str, str, str, str], str | None],
    ) -> dict[str, str]:
        """Fetch the files a workflow's detection depends on (first existing alternative)."""

        async def first_existing(
            alternatives: tuple[str, ...],
        ) -> tuple[str, str] | None:
            for path in alternatives:
                text = await self._fetch_text(file_obj, path, cache)
                if text is not None:
                    return path, text
            return None

        requests = related_file_requests(path=file_obj["path"], content=content)
        found = await asyncio.gather(*(first_existing(r) for r in requests))
        return dict(item for item in found if item is not None)

    async def _detect_agents(
        self,
        file_obj: FileObject,
        repo_full_name: str,
        setup_steps_by_repo: dict[tuple[str, str], CopilotSetupSteps],
        file_cache: dict[tuple[str, str, str, str], str | None],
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
                related_files=await self._related_files(file_obj, content, file_cache),
            )
        logger.debug(f"Skipping {path}: not a workflow file or agent profile")
        return []
