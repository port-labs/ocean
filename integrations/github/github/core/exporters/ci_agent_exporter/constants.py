from dataclasses import dataclass
from typing import Literal

DEFAULT_CI_AGENT_PATHS: list[str] = [
    ".github/workflows/*.yml",
    ".github/workflows/*.yaml",
    ".github/agents/*.md",
]

COPILOT_PROFILE_DIR_NAME = "agents"
COPILOT_SETUP_STEPS_PATH = ".github/workflows/copilot-setup-steps.yml"
COPILOT_SETUP_STEPS_JOB = "copilot-setup-steps"
MAX_PROMPT_LENGTH = 10_000

Detection = Literal["confirmed", "unconfirmed"]
AgentRole = Literal["agent", "reviewer"]


@dataclass(frozen=True)
class AgentActionSignature:
    """A GitHub Action (``uses: owner/repo[@ref]``) that runs an AI agent."""

    action: str
    provider: str
    vendor: str
    role: AgentRole = "agent"


# Catalogue of actions that run an AI agent.
AGENT_ACTIONS: tuple[AgentActionSignature, ...] = (
    AgentActionSignature(
        action="anthropics/claude-code-action",
        provider="claude-code-action",
        vendor="anthropic",
    ),
    AgentActionSignature(
        action="openai/codex-action",
        provider="codex-action",
        vendor="openai",
    ),
    AgentActionSignature(
        action="google-github-actions/run-gemini-cli",
        provider="gemini-cli-action",
        vendor="google",
    ),
    AgentActionSignature(
        action="anthropics/claude-code-security-review",
        provider="claude-code-security-review",
        vendor="anthropic",
        role="reviewer",
    ),
)

COPILOT_PROFILE_PROVIDER = "copilot-agent-profile"
COPILOT_PROFILE_VENDOR = "github"
