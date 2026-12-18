"""Detect the AI agents a GitHub Actions workflow runs.

Signals, checked per job and step in this order (the first step with a
signal makes the job an agent):

1. ``uses:`` of a known agent action (``anthropics/claude-code-action``...).
2. A ``run:`` line that starts an agent CLI headless (``claude -p``,
   ``codex exec``, ``gemini -p``, ``copilot -p``, Cursor ``agent -p``).
3. ``uses: ./path`` of a local composite action whose own steps match 1 or 2.
4. A ``run:`` line that executes a repository script importing an agent SDK
   (Claude Agent SDK, Vercel AI SDK agents, Pydantic AI).
5. Only when no step matched: a step assigning the Copilot coding agent
   (``copilot-swe-agent[bot]``) - a trigger for a GitHub-hosted agent.

A compiled GitHub Agentic Workflow (gh-aw) is one agent for the whole file.

Signals 3 and 4 need a second file. ``related_file_requests`` lists them so
the caller can fetch them; ``detect_workflow_agents`` then receives their
contents in ``related_files``. A file that was not fetched is not a signal.
"""

import json
import posixpath
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from loguru import logger
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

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
    MODEL_CREDENTIAL_HINT,
    MODEL_CREDENTIAL_ACTIONS,
    SCRIPT_EXTENSIONS,
    AgentActionSignature,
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
from github.core.exporters.ci_agent_exporter.sdk_scripts import (
    detect_agent_sdk,
    script_model,
)
from github.core.exporters.ci_agent_exporter.shell import (
    cli_prompt,
    command_name,
    flag_value,
    match_agent_cli,
    parse_commands,
    script_argument,
)

_SECRET_REFERENCE = re.compile(r"secrets\.([A-Za-z0-9_]+)")
_SKILL_REFERENCE = re.compile(r"(?<!\S)/([A-Za-z0-9][A-Za-z0-9_:.-]*)(?=\s|$)")
_RAW_USES_REFERENCE = re.compile(r"""\buses\s*:\s*["']?([^\s"'#,\]}]+)""")
_INPUT_EXPRESSION = re.compile(r"^\$\{\{\s*inputs\.([A-Za-z0-9_-]+)\s*\}\}$")
_COPILOT_ASSIGNEE = re.compile(COPILOT_ASSIGNEE_PATTERN, re.IGNORECASE)
_COPILOT_GRAPHQL_ASSIGN = re.compile(COPILOT_GRAPHQL_ASSIGN_PATTERN)
_MODEL_CREDENTIAL = re.compile(MODEL_CREDENTIAL_HINT, re.IGNORECASE)
_BASE_URL_SUFFIX = "_BASE_URL"
_CLOUD_PROVIDER_FLAGS = {
    "use_bedrock": "bedrock",
    "use_vertex": "vertex",
    "use_foundry": "foundry",
}
_CLOUD_PROVIDER_ENV_PREFIX = "CLAUDE_CODE_"
_TRUTHY_STRINGS = {"true", "1", "yes"}
_LOCAL_ACTION_FILES = ("action.yml", "action.yaml")
_WORKFLOWS_DIR = ".github/workflows"
# Claude Code (and so claude-code-action and the Agent SDK) reads its default
# model from this variable when no ``--model`` is given.
_ANTHROPIC_MODEL_ENV = "ANTHROPIC_MODEL"

# ``cd`` targets the scripts after it are relative to; an unknown target is
# kept as ``${{`` so ``_repo_path`` gives up on the scripts that follow.
_CHANGE_DIRECTORY = frozenset({"cd", "pushd"})
_UNKNOWN_DIRECTORY = "${{ unknown }}"
# The checkout root, as a ``working-directory`` may spell it.
_WORKSPACE_ROOT = re.compile(
    r"^(?:\$\{\{\s*github\.workspace\s*\}\}|\$GITHUB_WORKSPACE\b|\$\{GITHUB_WORKSPACE\})(?=/|$)"
)

RelatedFiles = Mapping[str, str]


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


def _uses_model_credentials(workflow: dict[str, Any], job: dict[str, Any]) -> bool:
    """Whether a job can reach a model: it names a model API credential or
    configures cloud credentials (Bedrock, Vertex).

    Used only to decide whether to open the scripts and local actions a job
    runs; an agent needs a model, and without this check every
    ``node build.js`` in every workflow would cost an API call.
    """
    if _MODEL_CREDENTIAL.search(_serialize(workflow.get("env"), job)):
        return True
    return any(
        str(step.get("uses", "")).lower().startswith(MODEL_CREDENTIAL_ACTIONS)
        for step in _steps(job)
    )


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


# --- signal 3: local composite actions -----------------------------------------


def _local_action_dir(uses: Any) -> str | None:
    if not isinstance(uses, str) or not uses.startswith("./"):
        return None
    directory = posixpath.normpath(uses.split("@")[0])
    if directory.startswith("..") or "${{" in directory:
        return None
    return "" if directory == "." else directory


def _local_action_paths(directory: str) -> tuple[str, ...]:
    return tuple(posixpath.join(directory, name) for name in _LOCAL_ACTION_FILES)


def _resolve_inputs(
    inner_with: dict[str, Any], caller_with: dict[str, Any], defaults: dict[str, Any]
) -> dict[str, Any]:
    """Replace ``${{ inputs.X }}`` in a composite step with the caller's value."""
    resolved: dict[str, Any] = {}
    for key, value in inner_with.items():
        match = _INPUT_EXPRESSION.match(value) if isinstance(value, str) else None
        if match:
            name = match.group(1)
            value = caller_with.get(
                name, as_dict(defaults.get(name)).get("default", value)
            )
        resolved[key] = value
    return resolved


def _composite_sign(
    step: dict[str, Any], related_files: RelatedFiles, job_text: str
) -> _Sign | None:
    directory = _local_action_dir(step.get("uses"))
    if directory is None:
        return None
    action_path = next(
        (p for p in _local_action_paths(directory) if p in related_files), None
    )
    if action_path is None:
        return None
    try:
        action = YAML(typ="safe").load(related_files[action_path])
    except YAMLError as exc:
        logger.warning(f"Failed to parse local action {action_path}: {exc}")
        return None
    action = as_dict(action)
    runs = as_dict(action.get("runs"))
    caller_with = as_dict(step.get("with"))
    defaults = as_dict(action.get("inputs"))
    inner_job_text = job_text + _serialize(runs)
    for inner_step in _steps(runs):
        inner_with = _resolve_inputs(
            as_dict(inner_step.get("with")), caller_with, defaults
        )
        sign = _action_sign(inner_step, inner_with) or _cli_sign(
            inner_step, inner_job_text
        )
        if sign:
            # Secrets reach a composite action through the caller's inputs/env.
            sign.step = step
            sign.with_inputs = {**caller_with, **inner_with}
            sign.details = sign.details.model_copy(
                update={
                    "source_path": action_path,
                    "action": sign.details.action or step["uses"],
                }
            )
            return sign
    return None


# --- signal 4: scripts that import an agent SDK -------------------------------


def _working_directory(
    workflow: dict[str, Any], job: dict[str, Any], step: dict[str, Any]
) -> str | None:
    for source in (
        step.get("working-directory"),
        as_dict(as_dict(job.get("defaults")).get("run")).get("working-directory"),
        as_dict(as_dict(workflow.get("defaults")).get("run")).get("working-directory"),
    ):
        if isinstance(source, str) and source.strip():
            return source.strip()
    return None


def _without_workspace_root(directory: str) -> str:
    """``${{ github.workspace }}/app`` or ``$GITHUB_WORKSPACE/app`` -> ``app``."""
    match = _WORKSPACE_ROOT.match(directory)
    return directory[match.end() :].lstrip("/") if match else directory


def _repo_path(path: str, working_directory: str | None) -> str | None:
    """A script path relative to the repository root, or None if unknowable.

    A path from the checkout root (``$GITHUB_WORKSPACE/...``) ignores the
    working directory.
    """
    if _WORKSPACE_ROOT.match(path):
        path, working_directory = _without_workspace_root(path), None
    if working_directory:
        working_directory = _without_workspace_root(working_directory)
    if working_directory:
        if "${{" in working_directory or working_directory.startswith(("/", "~")):
            return None
        path = posixpath.join(working_directory, path)
    if path.startswith(("/", "~")):
        return None
    normalized = posixpath.normpath(path)
    return None if normalized.startswith("..") else normalized


def _step_scripts(
    workflow: dict[str, Any], job: dict[str, Any], step: dict[str, Any]
) -> list[str]:
    run = step.get("run")
    if not isinstance(run, str):
        return []
    working_directory: str | None = _working_directory(workflow, job, step)
    # Directory at each enclosing subshell level, restored when it ends.
    outer: list[str | None] = []
    scripts = []
    for parsed in parse_commands(run):
        while len(outer) > parsed.depth:
            working_directory = outer.pop()
        while len(outer) < parsed.depth:
            outer.append(working_directory)
        command = parsed.tokens
        if command[0] in _CHANGE_DIRECTORY:
            working_directory = _changed_directory(working_directory, command[1:])
            continue
        script = script_argument(command)
        directory = (
            _changed_directory(working_directory, [parsed.cwd])
            if parsed.cwd
            else working_directory
        )
        resolved = _repo_path(script, directory) if script else None
        if resolved:
            scripts.append(resolved)
    return scripts


def _changed_directory(current: str | None, args: list[str]) -> str | None:
    """Working directory after ``cd DIR``; ``${{`` marks it as unknown."""
    if len(args) != 1:
        return _UNKNOWN_DIRECTORY
    target = args[0]
    if _WORKSPACE_ROOT.match(target):
        return _without_workspace_root(target) or None
    if "$" in target or target.startswith(("/", "~", "-")):
        return _UNKNOWN_DIRECTORY
    return posixpath.join(current, target) if current else target


def _script_sign(
    workflow: dict[str, Any],
    job: dict[str, Any],
    step: dict[str, Any],
    related_files: RelatedFiles,
) -> _Sign | None:
    for script in _step_scripts(workflow, job, step):
        content = related_files.get(script)
        signature = detect_agent_sdk(content)
        if signature and content is not None:
            return _Sign(
                provider=signature.provider,
                vendor=signature.vendor,
                step=step,
                details=AgentDetails(
                    mode="script",
                    entrypoint=script,
                    model=script_model(content),
                ),
            )
    return None


# --- signal 5: Copilot coding agent assignment ---------------------------------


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
    related_files: RelatedFiles,
) -> _JobSign | None:
    job_text = _serialize(workflow.get("env"), job)
    for step in _steps(job):
        sign = (
            _action_sign(step, as_dict(step.get("with")))
            or _cli_sign(step, job_text)
            or _composite_sign(step, related_files, job_text)
            or _script_sign(workflow, job, step, related_files)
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
    related_files: RelatedFiles,
) -> CiAgent:
    agent_job = gh_aw_agent_job(workflow)
    source_path = gh_aw_source_path(path)
    env = _merged_env(
        workflow.get("env"),
        agent_job.get("env"),
        *(step.get("env") for step in _steps(agent_job)),
    )
    details = gh_aw_details(
        workflow=workflow,
        source_path=source_path,
        source=related_files.get(source_path) if source_path else None,
    )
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
        reads_scripts = _uses_model_credentials(workflow, job)
        job_text = _serialize(workflow.get("env"), job)
        for step in _steps(job):
            if _action_sign(step, as_dict(step.get("with"))) or _cli_sign(
                step, job_text
            ):
                break
            directory = _local_action_dir(step.get("uses"))
            if directory is not None:
                requests.append(_local_action_paths(directory))
            if reads_scripts:
                requests.extend(
                    (script,) for script in _step_scripts(workflow, job, step)
                )
    return list(dict.fromkeys(requests))


def may_be_related_file(path: str) -> bool:
    """Whether a changed file could be one ``related_file_requests`` asks for."""
    name = posixpath.basename(path)
    return (
        name in _LOCAL_ACTION_FILES
        or path.endswith(SCRIPT_EXTENSIONS)
        # gh-aw sources sit next to their lock files.
        or (path.endswith(".md") and posixpath.dirname(path) == _WORKFLOWS_DIR)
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
    related_files: RelatedFiles | None = None,
) -> list[CiAgent]:
    """Detect the AI agents defined by one workflow file.

    One agent per file; when several jobs run an agent, one per job
    (``repo/path#job``). A compiled gh-aw workflow is always one agent. A file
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

    job_signs = [
        job_sign
        for job_name, job in _jobs(workflow)
        if (job_sign := _job_sign(workflow, job_name, job, related_files))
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
