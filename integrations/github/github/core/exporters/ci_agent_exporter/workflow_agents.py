"""Detect the AI agents a GitHub Actions workflow runs.

Signals, checked per job and step in this order (the first step with a
signal makes the job an agent):

1. ``uses:`` of a known agent action (``anthropics/claude-code-action``...).
2. A ``run:`` line that starts an agent CLI headless (``claude -p``,
   ``codex exec``, ``gemini -p``, ``copilot -p``, Cursor ``agent -p``).
3. Only when no step matched: a step assigning the Copilot coding agent
   (``copilot-swe-agent[bot]``) - a trigger for a GitHub-hosted agent.

A compiled GitHub Agentic Workflow (gh-aw) is one agent for the whole file.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from loguru import logger

from github.core.exporters.ci_agent_exporter.constants import (
    AGENT_ACTIONS,
    COPILOT_ASSIGN_PROVIDER,
    COPILOT_ASSIGN_VENDOR,
    COPILOT_ASSIGNEE_PATTERN,
    COPILOT_BOT_LOGIN,
    COPILOT_ASSIGNEES,
    COPILOT_GRAPHQL_ASSIGN_PATTERN,
    GH_ASSIGNEE_FLAGS,
    API_CLIENT_COMMANDS,
    GH_AW_PROVIDER,
    AgentActionSignature,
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
from github.core.exporters.ci_agent_exporter.models import (
    AgentDetails,
    CiAgent,
    WorkflowDetails,
)
from github.core.exporters.ci_agent_exporter.parsing import (
    as_dict,
    non_empty_str,
    parse_claude_args,
    split_names,
    truncate,
)
from github.core.exporters.ci_agent_exporter.shell import (
    cli_prompt,
    command_name,
    flag_value,
    match_agent_cli,
    parse_commands,
)

_SECRET_REFERENCE = re.compile(r"secrets\.([A-Za-z0-9_]+)")
_SKILL_REFERENCE = re.compile(r"(?<!\S)/([A-Za-z0-9][A-Za-z0-9_:.-]*)(?=\s|$)")
_RAW_USES_REFERENCE = re.compile(r"""\buses\s*:\s*["']?([^\s"'#,\]}]+)""")
_COPILOT_ASSIGNEE = re.compile(COPILOT_ASSIGNEE_PATTERN, re.IGNORECASE)
_COPILOT_GRAPHQL_ASSIGN = re.compile(COPILOT_GRAPHQL_ASSIGN_PATTERN)
_BASE_URL_SUFFIX = "_BASE_URL"
_CLOUD_PROVIDER_FLAGS = {
    "use_bedrock": "bedrock",
    "use_vertex": "vertex",
    "use_foundry": "foundry",
}
_CLOUD_PROVIDER_ENV_PREFIX = "CLAUDE_CODE_"
_TRUTHY_STRINGS = {"true", "1", "yes"}
# Claude Code (and so claude-code-action and the Agent SDK) reads its default
# model from this variable when no ``--model`` is given.
_ANTHROPIC_MODEL_ENV = "ANTHROPIC_MODEL"


@dataclass
class _Sign:
    """What one step revealed about the agent a job runs."""

    provider: str
    vendor: str
    step: dict[str, Any]
    role: AgentRole = "agent"
    with_inputs: dict[str, Any] = field(default_factory=dict)
    details: AgentDetails = field(default_factory=AgentDetails)


@dataclass(frozen=True)
class _JobSign:
    job_name: str
    job: dict[str, Any]
    sign: _Sign


# --- workflow structure ----------------------------------------------------


def _steps(container: dict[str, Any]) -> list[dict[str, Any]]:
    steps = container.get("steps")
    return [as_dict(step) for step in steps] if isinstance(steps, list) else []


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


def _serialize(*values: Any) -> str:
    return json.dumps(values, default=str)


# --- signal 1: agent actions -----------------------------------------------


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


def _action_sign(step: dict[str, Any], with_inputs: dict[str, Any]) -> _Sign | None:
    matched = _match_signature(step.get("uses"))
    if not matched:
        return None
    signature, action, version = matched
    claude_args = parse_claude_args(with_inputs.get("claude_args"))
    prompt = non_empty_str(with_inputs.get("prompt"))

    mode = None
    # claude-code-action: with a ``prompt`` it runs unattended (automation);
    # without one it reacts to @claude mentions (interactive).
    if signature.provider == "claude-code-action":
        mode = "automation" if prompt else "interactive"

    model = claude_args["model"] or with_inputs.get("model")
    return _Sign(
        provider=signature.provider,
        vendor=signature.vendor,
        role=signature.role,
        step=step,
        with_inputs=with_inputs,
        details=AgentDetails(
            mode=mode,
            action=action,
            version=version,
            model=str(model) if model else None,
            prompt=truncate(prompt) if prompt else None,
            allowed_tools=claude_args["allowed_tools"],
            mcp_config=claude_args["mcp_config"],
            declared_skills=sorted(set(_SKILL_REFERENCE.findall(prompt or ""))),
            declared_plugins=split_names(with_inputs.get("plugins")),
        ),
    )


# --- signal 2: agent CLIs in run steps ---------------------------------------


def _cli_sign(step: dict[str, Any], job_text: str) -> _Sign | None:
    run = step.get("run")
    if not isinstance(run, str):
        return None
    for parsed in parse_commands(run):
        command = parsed.tokens
        signature = match_agent_cli(command, job_text)
        if not signature:
            continue
        flags = parse_claude_args(" ".join(_quote(token) for token in command[1:]))
        model = flags["model"] or flag_value(command, "-m")
        if not model and signature.vendor == "anthropic":
            # ``ANTHROPIC_MODEL=... claude -p`` overrides the step's env.
            model = non_empty_str(parsed.env.get(_ANTHROPIC_MODEL_ENV))
        prompt = cli_prompt(signature, command)
        return _Sign(
            provider=signature.provider,
            vendor=signature.vendor,
            step=step,
            details=AgentDetails(
                mode="headless",
                model=model,
                prompt=truncate(prompt) if prompt else None,
                allowed_tools=flags["allowed_tools"],
                mcp_config=flags["mcp_config"],
                declared_skills=sorted(set(_SKILL_REFERENCE.findall(prompt or ""))),
            ),
        )
    return None


def _quote(token: str) -> str:
    # Re-quote so ``parse_claude_args`` (which shlex-splits) sees the same tokens.
    return "'" + token.replace("'", "'\"'\"'") + "'"


# --- signal 3: Copilot coding agent assignment ---------------------------------


def _assignee_values(command: list[str]) -> set[str]:
    """Lower-cased logins given to ``--add-assignee`` / ``--assignee``."""
    values: list[str] = []
    for index, token in enumerate(command):
        name, has_inline, inline = token.partition("=")
        if name not in GH_ASSIGNEE_FLAGS:
            continue
        if has_inline:
            values.append(inline)
        elif index + 1 < len(command):
            values.append(command[index + 1])
    return {login.strip().lower() for value in values for login in value.split(",")}


def _assigns_copilot(step: dict[str, Any]) -> bool:
    """Whether the step itself assigns the Copilot coding agent.

    ``github-script`` code is matched as text. In ``run:``, only commands that
    are executed count (``gh``, ``curl``), so an ``echo`` or a heredoc that
    merely shows the command is not an assignment.
    """
    if _COPILOT_ASSIGNEE.search(_serialize(step.get("with"))):
        return True
    run = step.get("run")
    if not isinstance(run, str):
        return False
    for parsed in parse_commands(run):
        command = parsed.tokens
        if command_name(command[0]) not in API_CLIENT_COMMANDS:
            continue
        if _assignee_values(command) & COPILOT_ASSIGNEES:
            return True
        if _COPILOT_ASSIGNEE.search(" ".join(command)):
            return True
    return False


def _graphql_assignment_step(steps: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The step that assigns Copilot through GraphQL, GitHub's documented way:
    one step looks up the ``copilot-swe-agent`` actor id, and the mutation
    uses it. The mutation must name the bot or read that lookup's outputs;
    the mutation alone can assign anyone.
    """
    texts = [_serialize(step.get("with"), step.get("run")) for step in steps]
    lookups = [
        str(step["id"])
        for step, text in zip(steps, texts)
        if step.get("id") and COPILOT_BOT_LOGIN in text.lower()
    ]
    for step, text in zip(steps, texts):
        if not _COPILOT_GRAPHQL_ASSIGN.search(text):
            continue
        if COPILOT_BOT_LOGIN in text.lower() or any(
            f"steps.{lookup}.outputs" in text for lookup in lookups
        ):
            return step
    return None


def _copilot_assign_sign(job: dict[str, Any]) -> _Sign | None:
    """A step that assigns an issue or PR to the Copilot coding agent."""
    steps = _steps(job)
    assigning = next((step for step in steps if _assigns_copilot(step)), None)
    if assigning is None:
        assigning = _graphql_assignment_step(steps)
    if assigning is None:
        return None
    return _Sign(
        provider=COPILOT_ASSIGN_PROVIDER,
        vendor=COPILOT_ASSIGN_VENDOR,
        role="trigger",
        step=assigning,
        details=AgentDetails(mode="assign"),
    )


# --- assembling agents ---------------------------------------------------------


def _job_sign(
    workflow: dict[str, Any],
    job_name: str,
    job: dict[str, Any],
) -> _JobSign | None:
    job_text = _serialize(workflow.get("env"), job)
    for step in _steps(job):
        sign = _action_sign(step, as_dict(step.get("with"))) or _cli_sign(
            step, job_text
        )
        if sign:
            return _JobSign(job_name, job, sign)
    sign = _copilot_assign_sign(job)
    return _JobSign(job_name, job, sign) if sign else None


def _find_secret_names(*sources: Any) -> list[str]:
    return sorted(set(_SECRET_REFERENCE.findall(_serialize(*sources))))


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
    job_sign: _JobSign,
    path: str,
    identifier: str,
    job: str | None,
    blob_sha: str | None,
) -> CiAgent:
    sign = job_sign.sign
    env_sources = (workflow.get("env"), job_sign.job.get("env"), sign.step.get("env"))
    env = _merged_env(*env_sources)
    details = sign.details
    if not details.model and sign.vendor == "anthropic":
        env_model = non_empty_str(env.get(_ANTHROPIC_MODEL_ENV))
        if env_model:
            details = details.model_copy(update={"model": env_model})
    return CiAgent(
        **_workflow_details(workflow, path).model_dump(),
        identifier=identifier,
        job=job,
        provider=sign.provider,
        vendor=sign.vendor,
        role=sign.role,
        runs_on=job_sign.job.get("runs-on"),
        permissions=job_sign.job.get("permissions", workflow.get("permissions")),
        timeout_minutes=job_sign.job.get("timeout-minutes"),
        # Names only, and only from the agent step, its job and the workflow.
        secret_names=_find_secret_names(
            *env_sources, sign.step.get("with"), sign.step.get("run")
        ),
        base_url_env_keys=_base_url_env_keys(env),
        cloud_provider=_cloud_provider(sign.with_inputs, env),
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
        *(step.get("env") for step in _steps(agent_job)),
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
        matched = _match_signature(uses)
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

    job_signs = [
        job_sign
        for job_name, job in _jobs(workflow)
        if (job_sign := _job_sign(workflow, job_name, job))
    ]
    multiple = len(job_signs) > 1
    return [
        _build_job_agent(
            workflow=workflow,
            job_sign=job_sign,
            path=path,
            identifier=(
                f"{base_identifier}#{job_sign.job_name}"
                if multiple
                else base_identifier
            ),
            job=job_sign.job_name if multiple else None,
            blob_sha=blob_sha,
        )
        for job_sign in job_signs
    ]
