"""The signals that show a workflow step runs, or hands work to, an AI agent.

Each detector looks at one step (or, for Copilot assignment, one job) and
returns an ``AgentSignal`` describing the agent, or None:

1. ``action_signal``: ``uses:`` of a known agent action
   (``anthropics/claude-code-action``...).
2. ``cli_signal``: a ``run:`` command that starts an agent CLI headless
   (``claude -p``, ``codex exec``, ``gemini -p``, ``copilot -p``, Cursor
   ``agent -p``).
3. ``composite_action_signal``: ``uses: ./path`` of a local composite action
   whose own steps match 1 or 2.
4. ``sdk_script_signal``: a ``run:`` command that executes a repository
   script importing an agent SDK (Claude Agent SDK, Vercel AI SDK agents,
   Pydantic AI).
5. ``copilot_assignment_signal``: a step assigning an issue or PR to the
   Copilot coding agent (``copilot-swe-agent``), a trigger for an agent that
   GitHub hosts.

Signals 3 and 4 read a second file (the ``action.yml`` or the script), passed
in ``related_files``; a file that was not fetched is not a signal.
``workflow_agents`` decides the order they are checked in and builds the
agents from them.
"""

import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from loguru import logger
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from github.core.exporters.ci_agent_exporter.agent_clis import (
    cli_prompt,
    flag_value,
    match_agent_cli,
)
from github.core.exporters.ci_agent_exporter.constants import (
    AGENT_ACTIONS,
    ANTHROPIC_MODEL_ENV,
    API_CLIENT_COMMANDS,
    COPILOT_ASSIGN_PROVIDER,
    COPILOT_ASSIGN_VENDOR,
    COPILOT_ASSIGNEE_PATTERN,
    COPILOT_ASSIGNEES,
    COPILOT_BOT_LOGIN,
    COPILOT_GRAPHQL_ASSIGN_PATTERN,
    GH_ASSIGNEE_FLAGS,
    AgentActionSignature,
    AgentRole,
)
from github.core.exporters.ci_agent_exporter.models import AgentDetails
from github.core.exporters.ci_agent_exporter.parsing import (
    as_dict,
    non_empty_str,
    parse_claude_args,
    serialize,
    split_names,
    steps_of,
    truncate,
)
from github.core.exporters.ci_agent_exporter.sdk_scripts import (
    detect_agent_sdk,
    script_model,
)
from github.core.exporters.ci_agent_exporter.shell import (
    command_name,
    parse_commands,
)
from github.core.exporters.ci_agent_exporter.step_scripts import step_scripts

# Contents of the other repository files a workflow refers to, by path.
RelatedFiles = Mapping[str, str]
LOCAL_ACTION_FILES = ("action.yml", "action.yaml")

_SKILL_REFERENCE = re.compile(r"(?<!\S)/([A-Za-z0-9][A-Za-z0-9_:.-]*)(?=\s|$)")
_COPILOT_ASSIGNEE = re.compile(COPILOT_ASSIGNEE_PATTERN, re.IGNORECASE)
_COPILOT_GRAPHQL_ASSIGN = re.compile(COPILOT_GRAPHQL_ASSIGN_PATTERN)
_INPUT_EXPRESSION = re.compile(r"^\$\{\{\s*inputs\.([A-Za-z0-9_-]+)\s*\}\}$")


@dataclass
class AgentSignal:
    """What one step revealed about the agent a job runs."""

    provider: str
    vendor: str
    step: dict[str, Any]
    role: AgentRole = "agent"
    with_inputs: dict[str, Any] = field(default_factory=dict)
    details: AgentDetails = field(default_factory=AgentDetails)


# --- signal 1: agent actions -------------------------------------------------


def match_action_signature(
    uses: Any,
) -> tuple[AgentActionSignature, str, str | None] | None:
    """Match a step's ``uses`` against the catalogue by exact ``owner/repo``.

    Returns the signature, the action as written and its ``@ref``. Exact match
    (or a sub-path like ``owner/repo/subdir``) so lookalikes such as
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


def action_signal(
    step: dict[str, Any], with_inputs: dict[str, Any] | None = None
) -> AgentSignal | None:
    """A step that uses a known agent action.

    ``with_inputs`` replaces the step's own ``with`` (a composite action's
    step, with the caller's inputs filled in).
    """
    matched = match_action_signature(step.get("uses"))
    if not matched:
        return None
    signature, action, version = matched
    if with_inputs is None:
        with_inputs = as_dict(step.get("with"))
    claude_args = parse_claude_args(with_inputs.get("claude_args"))
    prompt = non_empty_str(with_inputs.get("prompt"))
    model = claude_args["model"] or with_inputs.get("model")
    return AgentSignal(
        provider=signature.provider,
        vendor=signature.vendor,
        role=signature.role,
        step=step,
        with_inputs=with_inputs,
        details=AgentDetails(
            mode=_action_mode(signature, prompt),
            action=action,
            version=version,
            model=str(model) if model else None,
            prompt=truncate(prompt) if prompt else None,
            allowed_tools=claude_args["allowed_tools"],
            mcp_config=claude_args["mcp_config"],
            declared_skills=_declared_skills(prompt),
            declared_plugins=split_names(with_inputs.get("plugins")),
        ),
    )


def _action_mode(signature: AgentActionSignature, prompt: str | None) -> str | None:
    """claude-code-action runs unattended (``automation``) with a ``prompt``;
    without one it reacts to @claude mentions (``interactive``)."""
    if signature.provider != "claude-code-action":
        return None
    return "automation" if prompt else "interactive"


def _declared_skills(prompt: str | None) -> list[str]:
    """Slash commands named in a prompt (``/review``)."""
    return sorted(set(_SKILL_REFERENCE.findall(prompt or "")))


# --- signal 2: agent CLIs in run steps ---------------------------------------


def cli_signal(step: dict[str, Any], job_text: str) -> AgentSignal | None:
    """A ``run:`` step with a command that starts an agent CLI headless.

    ``job_text`` is the job's serialized content (see ``match_agent_cli``).
    """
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
            model = non_empty_str(parsed.env.get(ANTHROPIC_MODEL_ENV))
        prompt = cli_prompt(signature, command)
        return AgentSignal(
            provider=signature.provider,
            vendor=signature.vendor,
            step=step,
            details=AgentDetails(
                mode="headless",
                model=model,
                prompt=truncate(prompt) if prompt else None,
                allowed_tools=flags["allowed_tools"],
                mcp_config=flags["mcp_config"],
                declared_skills=_declared_skills(prompt),
            ),
        )
    return None


def _quote(token: str) -> str:
    # Re-quote so ``parse_claude_args`` (which shlex-splits) sees the same tokens.
    return "'" + token.replace("'", "'\"'\"'") + "'"


# --- signal 3: local composite actions ---------------------------------------


def local_action_dir(uses: Any) -> str | None:
    """The repository directory of a ``uses: ./path`` local action."""
    if not isinstance(uses, str) or not uses.startswith("./"):
        return None
    directory = posixpath.normpath(uses.split("@")[0])
    if directory.startswith("..") or "${{" in directory:
        return None
    return "" if directory == "." else directory


def local_action_paths(directory: str) -> tuple[str, ...]:
    """The files a local action in ``directory`` may be defined in."""
    return tuple(posixpath.join(directory, name) for name in LOCAL_ACTION_FILES)


def composite_action_signal(
    step: dict[str, Any], related_files: RelatedFiles, job_text: str
) -> AgentSignal | None:
    """A step using a local composite action whose own steps run an agent."""
    directory = local_action_dir(step.get("uses"))
    if directory is None:
        return None
    action_path = next(
        (p for p in local_action_paths(directory) if p in related_files), None
    )
    if action_path is None:
        return None
    action = _load_action(action_path, related_files[action_path])
    runs = as_dict(action.get("runs"))
    caller_with = as_dict(step.get("with"))
    defaults = as_dict(action.get("inputs"))
    inner_job_text = job_text + serialize(runs)
    for inner_step in steps_of(runs):
        inner_with = _resolve_inputs(
            as_dict(inner_step.get("with")), caller_with, defaults
        )
        signal = action_signal(inner_step, inner_with) or cli_signal(
            inner_step, inner_job_text
        )
        if signal:
            return _as_caller_signal(signal, step, action_path, caller_with, inner_with)
    return None


def _load_action(path: str, content: str) -> dict[str, Any]:
    try:
        return as_dict(YAML(typ="safe").load(content))
    except YAMLError as exc:
        logger.warning(f"Failed to parse local action {path}: {exc}")
        return {}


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


def _as_caller_signal(
    signal: AgentSignal,
    step: dict[str, Any],
    action_path: str,
    caller_with: dict[str, Any],
    inner_with: dict[str, Any],
) -> AgentSignal:
    """Attribute an agent found inside a composite action to the calling step,
    since secrets reach the action through the caller's inputs and env."""
    signal.step = step
    signal.with_inputs = {**caller_with, **inner_with}
    signal.details = signal.details.model_copy(
        update={
            "source_path": action_path,
            "action": signal.details.action or step["uses"],
        }
    )
    return signal


# --- signal 4: scripts that import an agent SDK -------------------------------


def sdk_script_signal(
    workflow: dict[str, Any],
    job: dict[str, Any],
    step: dict[str, Any],
    related_files: RelatedFiles,
) -> AgentSignal | None:
    """A ``run:`` step executing a repository script that imports an agent SDK."""
    for script in step_scripts(workflow, job, step):
        content = related_files.get(script)
        signature = detect_agent_sdk(content)
        if signature and content is not None:
            return AgentSignal(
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


# --- signal 5: Copilot coding agent assignment -------------------------------


def copilot_assignment_signal(job: dict[str, Any]) -> AgentSignal | None:
    """A step in the job that assigns an issue or PR to the Copilot coding agent."""
    steps = steps_of(job)
    assigning = next((step for step in steps if _assigns_copilot(step)), None)
    if assigning is None:
        assigning = _graphql_assignment_step(steps)
    if assigning is None:
        return None
    return AgentSignal(
        provider=COPILOT_ASSIGN_PROVIDER,
        vendor=COPILOT_ASSIGN_VENDOR,
        role="trigger",
        step=assigning,
        details=AgentDetails(mode="assign"),
    )


def _assigns_copilot(step: dict[str, Any]) -> bool:
    """Whether the step itself assigns the Copilot coding agent.

    ``github-script`` code is matched as text. In ``run:``, only commands that
    are executed count (``gh``, ``curl``), so an ``echo`` or a heredoc that
    merely shows the command is not an assignment.
    """
    if _COPILOT_ASSIGNEE.search(serialize(step.get("with"))):
        return True
    run = step.get("run")
    if not isinstance(run, str):
        return False
    return any(
        _api_call_assigns_copilot(parsed.tokens) for parsed in parse_commands(run)
    )


def _api_call_assigns_copilot(command: list[str]) -> bool:
    """A ``gh`` or ``curl`` command that assigns Copilot."""
    if command_name(command[0]) not in API_CLIENT_COMMANDS:
        return False
    if _assignee_values(command) & COPILOT_ASSIGNEES:
        return True
    return bool(_COPILOT_ASSIGNEE.search(" ".join(command)))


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


def _graphql_assignment_step(steps: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The step that assigns Copilot through GraphQL, GitHub's documented way:
    one step looks up the ``copilot-swe-agent`` actor id, and the mutation
    uses it. The mutation must name the bot or read that lookup's outputs;
    the mutation alone can assign anyone.
    """
    texts = [serialize(step.get("with"), step.get("run")) for step in steps]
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
