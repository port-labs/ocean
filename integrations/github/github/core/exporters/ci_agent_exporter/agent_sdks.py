"""Agent SDKs imported by repository scripts that a workflow runs.

A ``run:`` step that executes a script (``node scripts/triage.mjs``) is an
agent when the script imports an agent SDK. Each SDK is described by an
``AgentSdkSignature``: ``detect_agent_sdk`` finds the SDK a script imports,
and ``script_model`` reads the model the script asks for.
"""

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AgentSdkSignature:
    """An agent SDK, recognized by how a script imports it.

    ``provider`` and ``vendor`` are recorded on the agent. ``import_patterns``
    are regular expressions (matched line by line, comments removed); any one
    of them matching means the script imports the SDK's agent.
    """

    provider: str
    vendor: str
    import_patterns: tuple[str, ...]


# Only imports of an agent loop count: a script that imports a model client
# for one call (``generateText`` from ``ai``, the ``anthropic`` client) is not
# an agent.
AGENT_SDKS: tuple[AgentSdkSignature, ...] = (
    AgentSdkSignature(
        provider="claude-agent-sdk",
        vendor="anthropic",
        import_patterns=(
            # JavaScript/TypeScript, any form and any subpath of the package:
            # ``import { query } from "@anthropic-ai/claude-agent-sdk"``,
            # ``await import("@anthropic-ai/claude-agent-sdk")``,
            # ``require("@anthropic-ai/claude-agent-sdk")``.
            r"""(?:\bfrom|\bimport|\brequire)\s*\(?\s*["']@anthropic-ai/claude-agent-sdk(?:/[^"']*)?["']""",
            # Python: ``from claude_agent_sdk import query``,
            # ``import claude_agent_sdk``.
            r"^\s*(?:from|import)\s+claude_agent_sdk\b",
        ),
    ),
    AgentSdkSignature(
        provider="vercel-ai-sdk",
        vendor="vercel",
        import_patterns=(
            # The agent classes of the ``ai`` package, as an ES import:
            # ``import { ToolLoopAgent, tool } from "ai"``.
            r"""\bimport\s*\{[^}]*\b(?:ToolLoopAgent|Experimental_Agent)\b[^}]*\}\s*from\s*["']ai["']""",
            # ... or a CommonJS require:
            # ``const { ToolLoopAgent } = require("ai")``.
            r"""\{[^}]*\b(?:ToolLoopAgent|Experimental_Agent)\b[^}]*\}\s*=\s*require\(\s*["']ai["']\s*\)""",
        ),
    ),
    AgentSdkSignature(
        provider="pydantic-ai",
        vendor="pydantic",
        # The ``Agent`` class, not a model client (``pydantic_ai.models.openai``).
        import_patterns=(
            # ``from pydantic_ai import Agent``, also inside a parenthesized
            # import list and from ``pydantic_ai.agent``.
            r"^\s*from\s+pydantic_ai(?:\.agent)?\s+import\s+(?:\([^)]*|[^\n]*)\bAgent\b",
            # ``import pydantic_ai`` then ``pydantic_ai.Agent(...)``.
            r"\bpydantic_ai\.Agent\b",
        ),
    ),
)

_SDK_IMPORTS: tuple[tuple[AgentSdkSignature, tuple[re.Pattern[str], ...]], ...] = tuple(
    (
        signature,
        tuple(
            re.compile(pattern, re.MULTILINE) for pattern in signature.import_patterns
        ),
    )
    for signature in AGENT_SDKS
)
# Comments, removed before matching so an old import left in a comment does
# not count: ``/* ... */`` blocks, and ``//`` or ``#`` comments after
# whitespace or at a line start (so ``https://`` and ``obj.#field`` stay).
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT = re.compile(r"(?:^|(?<=\s))(?://|#).*$", re.MULTILINE)
# A model id written as a string literal: ``model: "openai/gpt-4.1"``,
# ``model="claude-sonnet-5-5"``, ``"model": "..."``, and the positional model
# of Pydantic AI's ``Agent("openai:gpt-4o")``.
_LITERAL_MODEL_PATTERNS = (
    re.compile(r"""\bmodel["']?\s*[:=]\s*["']([^"'\s]+)["']"""),
    re.compile(r"""\bAgent\(\s*["']([^"'\s]+)["']"""),
)
# A Vercel AI SDK provider call: ``model: anthropic("claude-sonnet-4-5")``,
# recorded as ``anthropic/claude-sonnet-4-5`` like an AI Gateway model id.
_PROVIDER_CALL_MODEL = re.compile(
    r"""\bmodel["']?\s*[:=]\s*([a-z][A-Za-z0-9_]*)\(\s*["']([^"'\s]+)["']"""
)


def detect_agent_sdk(content: Any) -> AgentSdkSignature | None:
    """Return the agent SDK a script imports, if any.

    Comments are removed first: an old import left in a comment is not one.
    """
    if not isinstance(content, str):
        return None
    code = _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", content))
    for signature, patterns in _SDK_IMPORTS:
        if any(pattern.search(code) for pattern in patterns):
            return signature
    return None


def script_model(content: str) -> str | None:
    """The first model id written as a literal in the script."""
    for pattern in _LITERAL_MODEL_PATTERNS:
        match = pattern.search(content)
        if match:
            return match.group(1)
    match = _PROVIDER_CALL_MODEL.search(content)
    return f"{match.group(1)}/{match.group(2)}" if match else None
