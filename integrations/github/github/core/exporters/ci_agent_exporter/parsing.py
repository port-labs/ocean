import re
import shlex
from typing import Any, TypedDict

from loguru import logger
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from github.core.exporters.ci_agent_exporter.constants import MAX_PROMPT_LENGTH


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _split_tools(value: str) -> list[str]:
    """Split a tool list on commas/whitespace, ignoring those inside parentheses."""
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(value):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(depth - 1, 0)
        elif depth == 0 and (char == "," or char.isspace()):
            parts.append(value[start:index])
            start = index + 1
    parts.append(value[start:])
    return [part.strip() for part in parts if part.strip()]


def _flag_groups(tokens: list[str]) -> list[tuple[str, list[str]]]:
    """Group tokens into ``(flag, values)``.

    ``--flag=value`` carries exactly one value; ``--flag a b`` takes every
    following token up to the next ``-`` or ``--`` flag.
    """
    groups: list[tuple[str, list[str]]] = []
    open_values: list[str] | None = None
    for token in tokens:
        if token.startswith("--"):
            flag, has_inline, inline = token.partition("=")
            values = [inline] if has_inline else []
            open_values = None if has_inline else values
            groups.append((flag, values))
        elif token.startswith("-") and len(token) > 1:
            open_values = None
        elif open_values is not None:
            open_values.append(token)
    return groups


class ClaudeArgs(TypedDict):
    model: str | None
    allowed_tools: list[str]
    mcp_config: list[str]


def parse_claude_args(claude_args: Any) -> ClaudeArgs:
    """Extract ``--model``, ``--allowedTools`` and ``--mcp-config`` from ``claude_args``."""
    result = ClaudeArgs(model=None, allowed_tools=[], mcp_config=[])
    if not isinstance(claude_args, str) or not claude_args.strip():
        return result
    try:
        tokens = shlex.split(claude_args)
    except ValueError:
        tokens = claude_args.split()

    for flag, values in _flag_groups(tokens):
        if flag == "--model":
            if values:
                result["model"] = values[0]
        elif flag == "--mcp-config":
            result["mcp_config"].extend(values)
        elif flag in ("--allowedTools", "--allowed-tools"):
            for value in values:
                result["allowed_tools"].extend(_split_tools(value))
    return result


def non_empty_str(value: Any) -> str | None:
    """Return ``value`` if it is a non-blank string, else None."""
    return value if isinstance(value, str) and value.strip() else None


def split_names(value: Any) -> list[str]:
    if not isinstance(value, str):
        return []
    return [name for name in re.split(r"[\s,]+", value) if name]


def truncate(text: str) -> str:
    return text[:MAX_PROMPT_LENGTH]


def string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return split_names(value)
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


# Opening/closing `---` must be on their own line (optional BOM/spaces).
_FRONTMATTER = re.compile(
    r"\A\ufeff?---[ \t]*\n(?:(?P<yaml>.*?)\n)?---[ \t]*(?:\n|\Z)", re.DOTALL
)


def parse_markdown_frontmatter(content: str) -> tuple[dict[str, Any] | None, str]:
    """Split a markdown file into YAML frontmatter and body.

    Returns ``(None, text)`` when the frontmatter is missing or invalid.
    """
    text = content.replace("\r\n", "\n")
    match = _FRONTMATTER.match(text)
    if not match:
        return None, text
    body = text[match.end() :].lstrip("\n")
    try:
        parsed = YAML(typ="safe").load(match.group("yaml") or "")
    except YAMLError as exc:
        logger.warning(f"Failed to parse agent profile frontmatter: {exc}")
        return None, body
    return (parsed, body) if isinstance(parsed, dict) else (None, body)
