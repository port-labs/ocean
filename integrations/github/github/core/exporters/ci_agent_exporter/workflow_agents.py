"""Detect the AI agents a GitHub Actions workflow runs.

Each job is checked step by step for a signal (see ``signals``), in this
order; the first step with a signal makes the job an agent:

1. ``uses:`` of a known agent action (``anthropics/claude-code-action``...).
2. A ``run:`` line that starts an agent CLI headless (``claude -p``,
   ``codex exec``, ``gemini -p``, ``copilot -p``, Cursor ``agent -p``).
3. Only when no step matched: a step assigning the Copilot coding agent
   (``copilot-swe-agent[bot]``) - a trigger for a GitHub-hosted agent.

A compiled GitHub Agentic Workflow (gh-aw) is one agent for the whole file.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from loguru import logger

from github.core.exporters.ci_agent_exporter.constants import (
    ANTHROPIC_MODEL_ENV,
    GH_AW_PROVIDER,
    AgentRole,
)
from github.core.exporters.ci_agent_exporter.gh_aw import (
    UNKNOWN_VENDOR,
    gh_aw_agent_job,
    gh_aw_details,
    gh_aw_vendor,
    is_gh_aw_uses,
    is_gh_aw_workflow,
)
from github.core.exporters.ci_agent_exporter.models import CiAgent, WorkflowDetails
from github.core.exporters.ci_agent_exporter.parsing import (
    as_dict,
    non_empty_str,
    serialize,
    steps_of,
)
from github.core.exporters.ci_agent_exporter.signals import (
    AgentSignal,
    action_signal,
    cli_signal,
    copilot_assignment_signal,
    match_action_signature,
)

_SECRET_REFERENCE = re.compile(r"secrets\.([A-Za-z0-9_]+)")
_RAW_USES_REFERENCE = re.compile(r"""\buses\s*:\s*["']?([^\s"'#,\]}]+)""")
_BASE_URL_SUFFIX = "_BASE_URL"
_CLOUD_PROVIDER_FLAGS = {
    "use_bedrock": "bedrock",
    "use_vertex": "vertex",
    "use_foundry": "foundry",
}
_CLOUD_PROVIDER_ENV_PREFIX = "CLAUDE_CODE_"
_TRUTHY_STRINGS = {"true", "1", "yes"}


@dataclass(frozen=True)
class _JobSignal:
    """The job an agent runs in and the signal that showed it."""

    job_name: str
    job: dict[str, Any]
    signal: AgentSignal


# --- workflow structure ----------------------------------------------------


def _jobs(workflow: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    for job_name, raw_job in as_dict(workflow.get("jobs")).items():
        yield str(job_name), as_dict(raw_job)


def _workflow_document(content: Any) -> dict[str, Any] | None:
    """Return the workflow mapping from parsed content, or None if there is none."""
    if isinstance(content, dict):
        return content
    if isinstance(content, list):
        for document in content:
            if isinstance(document, dict) and "jobs" in document:
                return document
    return None


def _triggers(workflow: dict[str, Any]) -> list[str]:
    on = workflow.get("on")
    if isinstance(on, str):
        return [on]
    if isinstance(on, dict | list):
        return [str(item) for item in on]
    return []


def _dispatch_inputs(workflow: dict[str, Any]) -> list[str]:
    dispatch = as_dict(as_dict(workflow.get("on")).get("workflow_dispatch"))
    return [str(name) for name in as_dict(dispatch.get("inputs"))]


def _repository_dispatch_types(workflow: dict[str, Any]) -> list[str]:
    dispatch = as_dict(as_dict(workflow.get("on")).get("repository_dispatch"))
    types = dispatch.get("types")
    if isinstance(types, str):
        return [types]
    return [str(item) for item in types] if isinstance(types, list) else []


# --- assembling agents ---------------------------------------------------------


def _job_signal(
    workflow: dict[str, Any],
    job_name: str,
    job: dict[str, Any],
) -> _JobSignal | None:
    """The first signal in the job, in the order the module docstring gives."""
    job_text = serialize(workflow.get("env"), job)
    for step in steps_of(job):
        signal = action_signal(step) or cli_signal(step, job_text)
        if signal:
            return _JobSignal(job_name, job, signal)
    signal = copilot_assignment_signal(job)
    return _JobSignal(job_name, job, signal) if signal else None


def _find_secret_names(*sources: Any) -> list[str]:
    return sorted(set(_SECRET_REFERENCE.findall(serialize(*sources))))


def _merged_env(*sources: Any) -> dict[str, Any]:
    return {
        str(key): value for source in sources for key, value in as_dict(source).items()
    }


def _cloud_provider(with_inputs: dict[str, Any], env: dict[str, Any]) -> str | None:
    for key, provider in _CLOUD_PROVIDER_FLAGS.items():
        candidates = (
            with_inputs.get(key),
            env.get(key.upper()),
            env.get(f"{_CLOUD_PROVIDER_ENV_PREFIX}{key.upper()}"),
        )
        if any(str(value).strip().lower() in _TRUTHY_STRINGS for value in candidates):
            return provider
    return None


def _base_url_env_keys(env: dict[str, Any]) -> list[str]:
    return sorted(key for key in env if key.upper().endswith(_BASE_URL_SUFFIX))


def _workflow_details(workflow: dict[str, Any], path: str) -> WorkflowDetails:
    return WorkflowDetails(
        name=str(workflow.get("name") or PurePosixPath(path).stem),
        path=path,
        triggers=_triggers(workflow),
        dispatch_inputs=_dispatch_inputs(workflow),
        repository_dispatch_types=_repository_dispatch_types(workflow),
    )


def _build_job_agent(
    *,
    workflow: dict[str, Any],
    job_signal: _JobSignal,
    path: str,
    identifier: str,
    job: str | None,
    blob_sha: str | None,
) -> CiAgent:
    signal = job_signal.signal
    env_sources = (
        workflow.get("env"),
        job_signal.job.get("env"),
        signal.step.get("env"),
    )
    env = _merged_env(*env_sources)
    details = signal.details
    if not details.model and signal.vendor == "anthropic":
        env_model = non_empty_str(env.get(ANTHROPIC_MODEL_ENV))
        if env_model:
            details = details.model_copy(update={"model": env_model})
    return CiAgent(
        **_workflow_details(workflow, path).model_dump(),
        identifier=identifier,
        job=job,
        provider=signal.provider,
        vendor=signal.vendor,
        role=signal.role,
        runs_on=job_signal.job.get("runs-on"),
        permissions=job_signal.job.get("permissions", workflow.get("permissions")),
        timeout_minutes=job_signal.job.get("timeout-minutes"),
        # Names only, and only from the agent step, its job and the workflow.
        secret_names=_find_secret_names(
            *env_sources, signal.step.get("with"), signal.step.get("run")
        ),
        base_url_env_keys=_base_url_env_keys(env),
        cloud_provider=_cloud_provider(signal.with_inputs, env),
        blob_sha=blob_sha,
        **details.model_dump(exclude_unset=True),
    )


def _build_gh_aw_agent(
    *,
    workflow: dict[str, Any],
    path: str,
    identifier: str,
    blob_sha: str | None,
) -> CiAgent:
    agent_job = gh_aw_agent_job(workflow)
    env = _merged_env(
        workflow.get("env"),
        agent_job.get("env"),
        *(step.get("env") for step in steps_of(agent_job)),
    )
    details = gh_aw_details(workflow=workflow)
    return CiAgent(
        **_workflow_details(workflow, path).model_dump(),
        identifier=identifier,
        provider=GH_AW_PROVIDER,
        vendor=gh_aw_vendor(details.engine),
        runs_on=agent_job.get("runs-on"),
        permissions=agent_job.get("permissions", workflow.get("permissions")),
        timeout_minutes=agent_job.get("timeout-minutes"),
        # The whole compiled file is the harness, so every reference counts.
        secret_names=_find_secret_names(workflow.get("jobs"), workflow.get("env")),
        base_url_env_keys=_base_url_env_keys(env),
        blob_sha=blob_sha,
        **details.model_dump(exclude_unset=True),
    )


def _raw_text_signature(content: Any) -> tuple[str, str, AgentRole] | None:
    """Find a known agent action in the ``uses:`` lines of unparsed workflow text."""
    if not isinstance(content, str):
        return None
    for uses in _RAW_USES_REFERENCE.findall(content):
        matched = match_action_signature(uses)
        if matched:
            signature = matched[0]
            return signature.provider, signature.vendor, signature.role
        if is_gh_aw_uses(uses):
            return GH_AW_PROVIDER, UNKNOWN_VENDOR, "agent"
    return None


def detect_workflow_agents(
    *,
    path: str,
    content: Any,
    repo_full_name: str,
    blob_sha: str | None = None,
) -> list[CiAgent]:
    """Detect the AI agents defined by one workflow file.

    One agent per file; when several jobs run an agent, one per job
    (``repo/path#job``). A compiled gh-aw workflow is always one agent. A file
    that cannot be parsed but visibly references an agent action is returned
    as ``unconfirmed`` with its path only.

    Secret *names* are recorded (never values), and only from the env/inputs
    of the agent step, its job and the workflow, not from unrelated steps.
    """
    base_identifier = f"{repo_full_name}/{path}"
    workflow = _workflow_document(content)

    if workflow is None:
        # Not valid YAML (or not a workflow mapping): fall back to scanning the
        # raw text so a typo does not hide an agent, but trust nothing else.
        raw = _raw_text_signature(content)
        if not raw:
            return []
        provider, vendor, role = raw
        logger.warning(
            f"Could not parse workflow {path} in {repo_full_name}; "
            f"registering it as an unconfirmed {provider} agent"
        )
        return [
            CiAgent(
                identifier=base_identifier,
                name=PurePosixPath(path).stem,
                path=path,
                provider=provider,
                vendor=vendor,
                role=role,
                detection="unconfirmed",
                blob_sha=blob_sha,
            )
        ]

    if is_gh_aw_workflow(workflow):
        return [
            _build_gh_aw_agent(
                workflow=workflow,
                path=path,
                identifier=base_identifier,
                blob_sha=blob_sha,
            )
        ]

    job_signals = [
        job_signal
        for job_name, job in _jobs(workflow)
        if (job_signal := _job_signal(workflow, job_name, job))
    ]
    multiple = len(job_signals) > 1
    return [
        _build_job_agent(
            workflow=workflow,
            job_signal=job_signal,
            path=path,
            identifier=(
                f"{base_identifier}#{job_signal.job_name}"
                if multiple
                else base_identifier
            ),
            job=job_signal.job_name if multiple else None,
            blob_sha=blob_sha,
        )
        for job_signal in job_signals
    ]
