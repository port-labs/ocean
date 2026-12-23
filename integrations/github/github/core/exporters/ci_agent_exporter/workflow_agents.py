"""Detect the AI agents a GitHub Actions workflow runs.

Each job is checked step by step for a signal (see ``signals``), in this
order; the first step with a signal makes the job an agent:

1. ``uses:`` of a known agent action (``anthropics/claude-code-action``...).
2. A ``run:`` line that starts an agent CLI headless (``claude -p``,
   ``codex exec``, ``gemini -p``, ``copilot -p``, Cursor ``agent -p``).
3. ``uses: ./path`` of a local composite action whose own steps match 1 or 2.
4. A ``run:`` line that executes a repository script importing an agent SDK
   (Claude Agent SDK, Vercel AI SDK agents, Pydantic AI).
5. Only when no step matched: a step assigning the Copilot coding agent
   (``copilot-swe-agent[bot]``) - a trigger for a GitHub-hosted agent.

A compiled GitHub Agentic Workflow (gh-aw) is one agent for the whole file;
its ``.md`` source alone, without the compiled ``.lock.yml``, is not an agent
(see ``gh_aw``).

A reusable workflow in the same repository (``jobs.<id>.uses:
./.github/workflows/x.yml``) is not followed from the caller. GitHub requires
it to live in ``.github/workflows/``, which this kind reads, so it is detected
as an agent of its own; following it too would record the same agent twice.

Signals 3 and 4 need a second file. ``related_file_requests`` lists them so
the caller can fetch them; ``detect_workflow_agents`` then receives their
contents in ``related_files``. A file that was not fetched is not a signal.
"""

import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from loguru import logger

from github.core.exporters.ci_agent_exporter.constants import (
    ANTHROPIC_MODEL_ENV,
    GH_AW_PROVIDER,
    MODEL_CREDENTIAL_ACTIONS,
    MODEL_CREDENTIAL_NAME_PATTERN,
    AgentRole,
)
from github.core.exporters.ci_agent_exporter.gh_aw import (
    UNKNOWN_VENDOR,
    gh_aw_agent_job,
    gh_aw_details,
    gh_aw_source_path,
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
    LOCAL_ACTION_FILES,
    AgentSignal,
    RelatedFiles,
    action_signal,
    cli_signal,
    composite_action_signal,
    copilot_assignment_signal,
    local_action_dir,
    local_action_paths,
    match_action_signature,
    sdk_script_signal,
)
from github.core.exporters.ci_agent_exporter.step_scripts import (
    SCRIPT_EXTENSIONS,
    step_scripts,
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
_MODEL_CREDENTIAL = re.compile(MODEL_CREDENTIAL_NAME_PATTERN, re.IGNORECASE)
_WORKFLOWS_DIR = ".github/workflows"


@dataclass(frozen=True)
class _JobSignal:
    """The job an agent runs in and the signal that showed it."""

    job_name: str
    job: dict[str, Any]
    signal: AgentSignal


# --- workflow structure ----------------------------------------------------


def _job_display_name(job_id: str, job: dict[str, Any]) -> str | None:
    name = str(job.get("name", job_id))
    if "${{" in name or as_dict(job.get("strategy")).get("matrix"):
        return None
    return name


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
    related_files: RelatedFiles,
) -> _JobSignal | None:
    """The first signal in the job, in the order the module docstring gives."""
    job_text = serialize(workflow.get("env"), job)
    for step in steps_of(job):
        signal = (
            action_signal(step)
            or cli_signal(step, job_text)
            or composite_action_signal(step, related_files, job_text)
            or sdk_script_signal(workflow, job, step, related_files)
        )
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
        job_display_name=_job_display_name(job_signal.job_name, job_signal.job),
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
    related_files: RelatedFiles,
) -> CiAgent:
    agent_job_id, agent_job = gh_aw_agent_job(workflow)
    source_path = gh_aw_source_path(path)
    env = _merged_env(
        workflow.get("env"),
        agent_job.get("env"),
        *(step.get("env") for step in steps_of(agent_job)),
    )
    details = gh_aw_details(
        workflow=workflow,
        source_path=source_path,
        source=related_files.get(source_path) if source_path else None,
    )
    return CiAgent(
        **_workflow_details(workflow, path).model_dump(),
        identifier=identifier,
        job_display_name=(
            _job_display_name(agent_job_id, agent_job) if agent_job_id else None
        ),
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


# --- related files -----------------------------------------------------------


def related_file_requests(*, path: str, content: Any) -> list[tuple[str, ...]]:
    """Other repository files the detection of this workflow needs.

    Each request is a tuple of alternative paths: the caller fetches the first
    one that exists. Returns gh-aw Markdown sources, the ``action.yml`` of
    local actions, and the scripts of jobs that use model credentials.

    Only steps before a job's first agent action or CLI matter, because the
    first step with a signal describes the job. Local actions are always
    read: a composite action wrapping an agent action needs no credential
    name in the caller. Scripts are read only for jobs that can reach a
    model, or every ``node build.js`` would cost an API call.
    """
    workflow = _workflow_document(content)
    if workflow is None:
        return []
    if is_gh_aw_workflow(workflow):
        source = gh_aw_source_path(path)
        return [(source,)] if source else []

    requests: list[tuple[str, ...]] = []
    for _job_name, job in _jobs(workflow):
        requests.extend(_job_file_requests(workflow, job))
    return list(dict.fromkeys(requests))


def _job_file_requests(
    workflow: dict[str, Any], job: dict[str, Any]
) -> list[tuple[str, ...]]:
    reads_scripts = _uses_model_credentials(workflow, job)
    job_text = serialize(workflow.get("env"), job)
    requests: list[tuple[str, ...]] = []
    for step in steps_of(job):
        if action_signal(step) or cli_signal(step, job_text):
            break
        directory = local_action_dir(step.get("uses"))
        if directory is not None:
            requests.append(local_action_paths(directory))
        if reads_scripts:
            requests.extend((script,) for script in step_scripts(workflow, job, step))
    return requests


def _uses_model_credentials(workflow: dict[str, Any], job: dict[str, Any]) -> bool:
    """Whether a job can reach a model: it names a model API credential or
    configures cloud credentials (Bedrock, Vertex).

    Used only to decide whether to open the scripts a job runs; an agent
    needs a model, and without this check every ``node build.js`` in every
    workflow would cost an API call.
    """
    if _MODEL_CREDENTIAL.search(serialize(workflow.get("env"), job)):
        return True
    return any(
        str(step.get("uses", "")).lower().startswith(MODEL_CREDENTIAL_ACTIONS)
        for step in steps_of(job)
    )


def may_be_related_file(path: str) -> bool:
    """Whether a changed file could be one ``related_file_requests`` asks for."""
    name = posixpath.basename(path)
    return (
        name in LOCAL_ACTION_FILES
        or path.endswith(SCRIPT_EXTENSIONS)
        # gh-aw sources sit next to their lock files.
        or (path.endswith(".md") and posixpath.dirname(path) == _WORKFLOWS_DIR)
    )


# --- detection ---------------------------------------------------------------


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
    related_files: RelatedFiles | None = None,
) -> list[CiAgent]:
    """Detect the AI agents defined by one workflow file.

    One agent per file; when several jobs run an agent, one per job
    (``repo/path:job``). A compiled gh-aw workflow is always one agent, found
    from its ``.lock.yml`` (a ``.md`` source alone is not an agent). A file
    that cannot be parsed but visibly references an agent action is returned
    as ``unconfirmed`` with its path only.

    ``related_files`` holds the contents of the files listed by
    ``related_file_requests`` that exist, keyed by path.

    Secret *names* are recorded (never values), and only from the env/inputs
    of the agent step, its job and the workflow, not from unrelated steps.
    """
    related_files = related_files or {}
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
                related_files=related_files,
            )
        ]

    job_signals = [
        job_signal
        for job_name, job in _jobs(workflow)
        if (job_signal := _job_signal(workflow, job_name, job, related_files))
    ]
    multiple = len(job_signals) > 1
    return [
        _build_job_agent(
            workflow=workflow,
            job_signal=job_signal,
            path=path,
            identifier=(
                f"{base_identifier}:{job_signal.job_name}"
                if multiple
                else base_identifier
            ),
            job=job_signal.job_name if multiple else None,
            blob_sha=blob_sha,
        )
        for job_signal in job_signals
    ]
