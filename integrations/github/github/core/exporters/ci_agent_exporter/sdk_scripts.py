"""Recognise agent code: a script that a workflow runs and that imports an agent SDK."""

import re
from typing import Any

from github.core.exporters.ci_agent_exporter.constants import (
    AGENT_SDKS,
    AgentSdkSignature,
)

_SDK_PATTERNS = tuple(
    (signature, re.compile(signature.pattern, re.MULTILINE)) for signature in AGENT_SDKS
)
# ``model: "openai/gpt-4.1"`` / ``model="claude-sonnet-5-5"`` /
# ``"model": "..."`` and the positional model of ``Agent("openai:gpt-4o")``
# (Pydantic AI).
_MODEL_PATTERNS = (
    re.compile(r"""\bmodel["']?\s*[:=]\s*["']([^"'\s]+)["']"""),
    re.compile(r"""\bAgent\(\s*["']([^"'\s]+)["']"""),
)
# A Vercel AI SDK provider call: ``model: anthropic("claude-sonnet-4-5")``,
# recorded as ``anthropic/claude-sonnet-4-5`` like an AI Gateway model id.
_PROVIDER_MODEL = re.compile(
    r"""\bmodel["']?\s*[:=]\s*([a-z][A-Za-z0-9_]*)\(\s*["']([^"'\s]+)["']"""
)


def detect_agent_sdk(content: Any) -> AgentSdkSignature | None:
    """Return the agent SDK a script imports, if any."""
    if not isinstance(content, str):
        return None
    for signature, pattern in _SDK_PATTERNS:
        if pattern.search(content):
            return signature
    return None


def script_model(content: str) -> str | None:
    """The first model id written as a literal in the script."""
    for pattern in _MODEL_PATTERNS:
        match = pattern.search(content)
        if match:
            return match.group(1)
    match = _PROVIDER_MODEL.search(content)
    return f"{match.group(1)}/{match.group(2)}" if match else None
