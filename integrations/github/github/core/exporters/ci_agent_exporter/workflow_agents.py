import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from loguru import logger

from github.core.exporters.ci_agent_exporter.constants import (
    AGENT_ACTIONS,
    AgentActionSignature,
)
from github.core.exporters.ci_agent_exporter.models import CiAgent
from github.core.exporters.ci_agent_exporter.parsing import (
    as_dict,
    non_empty_str,
    parse_claude_args,
    split_names,
    truncate,
)

_SECRET_REFERENCE = re.compile(r"secrets\.([A-Za-z0-9_]+)")
_SKILL_REFERENCE = re.compile(r"(?<!\S)/([A-Za-z0-9][A-Za-z0-9_:.-]*)(?=\s|$)")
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
class _AgentStep:
    job_name: str
    job: dict[str, Any]
    step: dict[str, Any]
    signature: AgentActionSignature
    action: str
    version: str | None


def _match_signature(uses: Any) -> tuple[AgentActionSignature, str, str | None] | None:
    """Match a step's ``uses`` against the catalogue by exact ``owner/repo``.

    Exact match (or a sub-path like ``owner/repo/subdir``) so lookalikes such as
    ``someone/anthropics/claude-code-action`` or local/docker actions are not
    mistaken for an agent.
    """
    if not isinstance(uses, str):
        return None
    action, _, version = uses.strip().partition("@")
    if action.startswith(("./", "docker://")):
        return None
    normalized = action.lower()
    for signature in AGENT_ACTIONS:
        if normalized == signature.action or normalized.startswith(
            f"{signature.action}/"
        ):
            return signature, action, version or None
    return None


def _first_agent_step(job_name: str, job: dict[str, Any]) -> _AgentStep | None:
    """Return the first step of a job that runs an agent action, if any."""
    steps = job.get("steps")
    if not isinstance(steps, list):
        return None
    for raw_step in steps:
        step = as_dict(raw_step)
        matched = _match_signature(step.get("uses"))
        if matched:
            signature, action, version = matched
            return _AgentStep(job_name, job, step, signature, action, version)
    return None


def _iter_agent_steps(workflow: dict[str, Any]) -> Iterator[_AgentStep]:
    """Yield the first agent step of every job that runs one."""
    for job_name, raw_job in as_dict(workflow.get("jobs")).items():
        agent_step = _first_agent_step(str(job_name), as_dict(raw_job))
        if agent_step:
            yield agent_step


def _triggers(workflow: dict[str, Any]) -> list[str]:
    on = workflow.get("on")
    if isinstance(on, str):
        return [on]
    if isinstance(on, dict | list):
        return [str(item) for item in on]
    return []


def _find_secret_names(*sources: Any) -> list[str]:
    names: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, str):
            names.update(_SECRET_REFERENCE.findall(value))
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    for source in sources:
        walk(source)
    return sorted(names)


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


def _build_action_agent(
    *,
    workflow: dict[str, Any],
    agent_step: _AgentStep,
    path: str,
    identifier: str,
    job: str | None,
    blob_sha: str | None,
) -> CiAgent:
    signature = agent_step.signature
    with_inputs = as_dict(agent_step.step.get("with"))
    claude_args = parse_claude_args(with_inputs.get("claude_args"))

    prompt = non_empty_str(with_inputs.get("prompt"))

    mode = None
    # claude-code-action: with a ``prompt`` it runs unattended (automation);
    # without one it reacts to @claude mentions (interactive).
    if signature.provider == "claude-code-action":
        mode = "automation" if prompt else "interactive"

    model = claude_args["model"] or with_inputs.get("model")
    permissions = agent_step.job.get("permissions", workflow.get("permissions"))

    env_sources = (
        workflow.get("env"),
        agent_step.job.get("env"),
        agent_step.step.get("env"),
    )
    env = {
        str(key): value
        for source in env_sources
        for key, value in as_dict(source).items()
    }
    base_url_env_keys = sorted(
        key for key in env if key.upper().endswith(_BASE_URL_SUFFIX)
    )

    return CiAgent(
        identifier=identifier,
        name=str(workflow.get("name") or PurePosixPath(path).stem),
        path=path,
        job=job,
        provider=signature.provider,
        vendor=signature.vendor,
        role=signature.role,
        mode=mode,
        action=agent_step.action,
        version=agent_step.version,
        triggers=_triggers(workflow),
        runs_on=agent_step.job.get("runs-on"),
        permissions=permissions,
        timeout_minutes=agent_step.job.get("timeout-minutes"),
        model=str(model) if model else None,
        prompt=truncate(prompt) if prompt else None,
        allowed_tools=claude_args["allowed_tools"],
        mcp_config=claude_args["mcp_config"],
        declared_skills=sorted(set(_SKILL_REFERENCE.findall(prompt or ""))),
        declared_plugins=split_names(with_inputs.get("plugins")),
        secret_names=_find_secret_names(*env_sources, agent_step.step.get("with")),
        base_url_env_keys=base_url_env_keys,
        cloud_provider=_cloud_provider(with_inputs, env),
        blob_sha=blob_sha,
    )


def _workflow_document(content: Any) -> dict[str, Any] | None:
    """Return the workflow mapping from parsed content, or None if there is none."""
    if isinstance(content, dict):
        return content
    if isinstance(content, list):
        for document in content:
            if isinstance(document, dict) and "jobs" in document:
                return document
    return None


def _raw_text_signature(content: Any) -> AgentActionSignature | None:
    """Find a catalogue action in the ``uses:`` lines of unparsed workflow text."""
    if not isinstance(content, str):
        return None
    for uses in _RAW_USES_REFERENCE.findall(content):
        matched = _match_signature(uses)
        if matched:
            return matched[0]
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
    (``repo/path#job``). A file that cannot be parsed but visibly references an
    agent action is returned as ``unconfirmed`` with its path only.

    Only the first agent step of each job is considered. Secret *names* are
    recorded (never values), and only from the env/inputs of the agent step,
    its job and the workflow, not from unrelated steps.
    """
    base_identifier = f"{repo_full_name}/{path}"
    workflow = _workflow_document(content)

    if workflow is None:
        # Not valid YAML (or not a workflow mapping): fall back to scanning the
        # raw text so a typo does not hide an agent, but trust nothing else.
        signature = _raw_text_signature(content)
        if not signature:
            return []
        logger.warning(
            f"Could not parse workflow {path} in {repo_full_name}; "
            f"registering it as an unconfirmed {signature.provider} agent"
        )
        return [
            CiAgent(
                identifier=base_identifier,
                name=PurePosixPath(path).stem,
                path=path,
                provider=signature.provider,
                vendor=signature.vendor,
                role=signature.role,
                detection="unconfirmed",
                blob_sha=blob_sha,
            )
        ]

    agent_steps = list(_iter_agent_steps(workflow))
    multiple = len(agent_steps) > 1
    return [
        _build_action_agent(
            workflow=workflow,
            agent_step=agent_step,
            path=path,
            identifier=(
                f"{base_identifier}#{agent_step.job_name}"
                if multiple
                else base_identifier
            ),
            job=agent_step.job_name if multiple else None,
            blob_sha=blob_sha,
        )
        for agent_step in agent_steps
    ]
