"""Find the repository scripts a ``run:`` step executes.

``script_argument`` reads one command (``node scripts/agent.mjs``), and
``step_scripts`` resolves every script of a step to a path from the
repository root, following the step's ``working-directory`` and the ``cd``
commands before it. A path that cannot be known for sure is skipped.
"""

import posixpath
import re
from typing import Any

from github.core.exporters.ci_agent_exporter.parsing import as_dict
from github.core.exporters.ci_agent_exporter.shell import (
    command_name,
    parse_commands,
)

SCRIPT_EXTENSIONS = (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".py")
# Interpreters whose first file argument is the script they run.
_SCRIPT_RUNNERS = frozenset(
    {"node", "tsx", "ts-node", "bun", "deno", "python", "python3"}
)
_PYTHON_RUNNER = re.compile(r"python3?(?:\.\d+)?")
_PYTHON_NON_SCRIPT_FLAGS = frozenset({"-m", "-c"})
_NODE_NON_SCRIPT_FLAGS = frozenset({"-e", "--eval", "-p", "--print"})
_SCRIPT_SUBCOMMANDS = frozenset({"run"})
# Runner flags whose value is a file but not the program
# (``node --require ./setup.js app.js``).
_NODE_VALUE_FLAGS = frozenset(
    {"-r", "--require", "--import", "--loader", "--experimental-loader", "--env-file"}
)
_RUNNER_VALUE_FLAGS: dict[str, frozenset[str]] = {
    "node": _NODE_VALUE_FLAGS,
    "tsx": _NODE_VALUE_FLAGS | {"--tsconfig"},
    "ts-node": _NODE_VALUE_FLAGS | {"-P", "--project"},
    "bun": frozenset({"-r", "--preload", "--env-file", "-c", "--config"}),
    "deno": frozenset({"-c", "--config", "--import-map"}),
}

# Scripts named from the checkout root keep this prefix, so they are resolved
# from the root rather than the working directory.
WORKSPACE_ROOT_PREFIX = "$GITHUB_WORKSPACE/"
_WORKSPACE_PREFIXES = ("$GITHUB_WORKSPACE/", "${GITHUB_WORKSPACE}/")
# The checkout root, as a ``working-directory`` or ``cd`` may spell it.
_WORKSPACE_ROOT = re.compile(
    r"^(?:\$\{\{\s*github\.workspace\s*\}\}|\$GITHUB_WORKSPACE\b|\$\{GITHUB_WORKSPACE\})(?=/|$)"
)
# ``cd`` targets the scripts after it are relative to; an unknown target is
# kept as ``${{`` so ``_repo_path`` gives up on the scripts that follow.
_CHANGE_DIRECTORY = frozenset({"cd", "pushd"})
_UNKNOWN_DIRECTORY = "${{ unknown }}"


def script_argument(command: list[str]) -> str | None:
    """The repository script a command executes (``node scripts/agent.mjs``).

    Returns None for inline code (``python -c``, ``node -e``), modules
    (``python -m``) and paths built from expressions or variables. A path
    from the checkout root keeps the ``$GITHUB_WORKSPACE/`` prefix.
    """
    command = [_rooted(token) for token in command]
    name = command_name(command[0])
    if command[0].endswith(SCRIPT_EXTENSIONS):
        candidate: str | None = command[0]
    elif name in _SCRIPT_RUNNERS or _PYTHON_RUNNER.fullmatch(name):
        candidate = _runner_script(name, command[1:])
    else:
        return None
    if not candidate:
        return None
    unrooted = candidate.removeprefix(WORKSPACE_ROOT_PREFIX)
    if "$" in unrooted or "{{" in unrooted:
        return None
    return candidate


def step_scripts(
    workflow: dict[str, Any], job: dict[str, Any], step: dict[str, Any]
) -> list[str]:
    """Paths, from the repository root, of the scripts a ``run:`` step executes."""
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


def _runner_script(runner: str, args: list[str]) -> str | None:
    """The script file an interpreter runs, skipping its options."""
    stop_flags = (
        _PYTHON_NON_SCRIPT_FLAGS
        if runner.startswith("python")
        else _NODE_NON_SCRIPT_FLAGS
    )
    value_flags = _RUNNER_VALUE_FLAGS.get(runner, frozenset())
    remaining = iter(args)
    for arg in remaining:
        if arg in stop_flags:
            return None
        if arg in value_flags:
            next(remaining, None)
            continue
        if arg.startswith("-") or arg in _SCRIPT_SUBCOMMANDS:
            continue
        if arg.endswith(SCRIPT_EXTENSIONS):
            return arg
    return None


def _rooted(token: str) -> str:
    """``${GITHUB_WORKSPACE}/a.mjs`` -> ``$GITHUB_WORKSPACE/a.mjs``."""
    for prefix in _WORKSPACE_PREFIXES:
        if token.startswith(prefix):
            return WORKSPACE_ROOT_PREFIX + token[len(prefix) :]
    return token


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
