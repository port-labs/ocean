import asyncio
from typing import Any, cast
from urllib.parse import quote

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
    may_be_related_file,
    related_file_requests,
)
from github.core.exporters.file_exporter.core import RestFileExporter
from github.core.exporters.file_exporter.utils import (
    FileObject,
    decode_content,
    parse_content,
)
from github.core.options import FileContentOptions, ListFileSearchOptions
from github.helpers.utils import IgnoredError
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

# Only a missing related file is an answer; any other error must fail the kind.
_MISSING_FILE = [IgnoredError(status=404, message="Resource not found at endpoint")]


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

    async def get_workflow_agent_ids(
        self,
        *,
        organization: str,
        repo_name: str,
        repo_full_name: str,
        path: str,
        ref: str,
        file_cache: dict[tuple[str, str, str, str], str | None],
    ) -> list[str] | None:
        """``external_id`` of each agent the workflow file defines at ``ref``.

        Empty when the file runs no agent. None when it cannot be told: there is
        no file to read, or no agent was found but a job calls a reusable
        workflow, which detection does not follow.
        """
        content = await self._read_text(organization, repo_name, ref, path)
        if content is None:
            return None
        file_obj = cast(
            FileObject,
            {
                "organization": organization,
                "repository": {"name": repo_name},
                "branch": ref,
                "path": path,
            },
        )
        parsed = parse_content(content, path)
        agents = detect_workflow_agents(
            path=path,
            content=parsed,
            repo_full_name=repo_full_name,
            related_files=await self._related_files(file_obj, parsed, file_cache),
        )
        jobs = parsed.get("jobs") if isinstance(parsed, dict) else None
        if (
            not agents
            and isinstance(jobs, dict)
            and any(isinstance(job, dict) and "uses" in job for job in jobs.values())
        ):
            return None
        base = f"{repo_full_name}/{path}"
        return [
            (
                base
                if agent.identifier == base
                else f"{base}:{agent.job_display_name or agent.job}"
            )
            for agent in agents
        ]

    def _changed(self, path: str, changed_paths: set[str]) -> bool:
        """A workflow is re-read when it changed, or when a file it may read
        did: a script, a local ``action.yml``, or a gh-aw Markdown source.

        Which workflow reads which file is only known after reading the
        workflows, so such a change re-reads every workflow of the repository.
        """
        return super()._changed(path, changed_paths) or (
            is_workflow_path(path) and any(map(may_be_related_file, changed_paths))
        )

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
        """Text of another file on the branch being synced, or None if missing.

        Only a missing file (404) or a path that is not a file is None. Any
        other error, a 403 included, propagates: Ocean then fails the kind and
        skips its delete phase instead of deleting the agents the failure
        would hide. A file too large for the Contents API is read as a blob.
        Errors are not cached.
        """
        key = (
            file_obj["organization"],
            file_obj["repository"]["name"],
            file_obj["branch"],
            path,
        )
        if key not in cache:
            cache[key] = await self._read_text(*key)
        return cache[key]

    async def _read_text(
        self, organization: str, repo_name: str, branch: str, path: str
    ) -> str | None:
        repo_url = f"{self.client.base_url}/repos/{organization}/{repo_name}"
        logger.info(
            f"Fetching file: {path} from {repo_name}@{branch} from {organization}"
        )
        response = await self.client.send_api_request(
            f"{repo_url}/contents/{quote(path)}",
            params={"ref": branch},
            ignored_errors=_MISSING_FILE,
            ignore_default_errors=False,
        )
        if not isinstance(response, dict) or response.get("type") != "file":
            # Missing, a directory, or a symlink/submodule: not a script.
            return None
        content, encoding = response.get("content"), response.get("encoding")
        if not content or encoding != "base64":
            # Over 1 MB the Contents API omits the content; the blob has it.
            blob = await self.client.send_api_request(
                f"{repo_url}/git/blobs/{response['sha']}",
                ignore_default_errors=False,
            )
            content, encoding = blob.get("content"), blob.get("encoding")
        if not isinstance(content, str) or encoding != "base64":
            return None
        return decode_content(content, encoding)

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
