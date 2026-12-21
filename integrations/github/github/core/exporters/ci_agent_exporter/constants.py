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
# What the AI does in the workflow, so Port can tell them apart:
#
# ``agent``: the workflow runs the AI itself and it does open-ended work that
#   can change code or post results, such as ``anthropics/claude-code-action``,
#   ``claude -p`` or a compiled gh-aw workflow. The default.
# ``reviewer``: the workflow runs the AI only to review a change and comment
#   on it, without acting on its own, such as
#   ``anthropics/claude-code-security-review``.
# ``trigger``: the workflow does not run any AI. It hands work to an agent
#   that GitHub hosts, such as assigning an issue to the Copilot coding agent
#   (``copilot-swe-agent``); the agent then works outside this workflow.
AgentRole = Literal["agent", "reviewer", "trigger"]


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


# Claude Code (and so claude-code-action and the Agent SDK) reads its default
# model from this variable when no ``--model`` is given.
ANTHROPIC_MODEL_ENV = "ANTHROPIC_MODEL"

# GitHub Agentic Workflows (gh-aw): compiled ``.lock.yml`` files.
GH_AW_PROVIDER = "gh-aw"
GH_AW_ACTION_PREFIXES = ("github/gh-aw-actions/", "github/gh-aw/", "githubnext/gh-aw/")
GH_AW_ENGINE_ENV = "GH_AW_INFO_ENGINE_ID"
GH_AW_AGENT_JOB = "agent"
GH_AW_LOCK_SUFFIX = ".lock.yml"
GH_AW_DEFAULT_ENGINE = "copilot"
GH_AW_ENGINE_VENDORS: dict[str, str] = {
    "copilot": "github",
    "claude": "anthropic",
    "codex": "openai",
    "gemini": "google",
    "agy": "google",
}

# A job that assigns an issue or PR to the Copilot coding agent.
COPILOT_ASSIGN_PROVIDER = "copilot-coding-agent"
COPILOT_ASSIGN_VENDOR = "github"
# Only an assignment counts: a script that merely checks whether a PR was
# opened by ``copilot-swe-agent[bot]`` (to label or approve it) is not one.
# Matched in ``github-script`` code and in the arguments of API clients.
COPILOT_ASSIGNEE_PATTERN = (
    r"""addAssignees[^\]]{0,200}?copilot-swe-agent"""
    r"""|assignees\W{0,6}[:=]\s*\[[^\]]{0,120}?copilot-swe-agent"""
    r"""|assignees\[\]=["']?copilot-swe-agent"""
)
# ``gh issue edit --add-assignee @copilot`` (logins are case-insensitive).
COPILOT_ASSIGNEES = frozenset(
    {"@copilot", "copilot-swe-agent", "copilot-swe-agent[bot]"}
)
GH_ASSIGNEE_FLAGS = frozenset({"--add-assignee", "--assignee"})
# Commands whose arguments can carry an assignment request.
API_CLIENT_COMMANDS = frozenset({"gh", "curl"})
# GraphQL assignment (GitHub's documented way): one step looks up the
# ``copilot-swe-agent`` actor id, another runs one of these mutations.
COPILOT_BOT_LOGIN = "copilot-swe-agent"
COPILOT_GRAPHQL_ASSIGN_PATTERN = (
    r"\b(?:replaceActorsForAssignable|addAssigneesToAssignable)\b"
)

# A job must reach a model before the scripts or local actions it runs are
# opened (one API call each). Matched against env keys and secret names.
MODEL_CREDENTIAL_HINT = (
    r"ANTHROPIC|CLAUDE|OPENAI|CODEX|GEMINI|GOOGLE_GENERATIVE_AI|GOOGLE_API_KEY"
    r"|VERTEX|BEDROCK"
    r"|AZURE_AI|MISTRAL|GROQ|OPENROUTER|AI_GATEWAY|COHERE|DEEPSEEK|XAI_API"
    r"|LLM|CURSOR_API_KEY|COPILOT_GITHUB_TOKEN"
)
# Cloud logins that give a job model access without an API key (Bedrock, Vertex).
MODEL_CREDENTIAL_ACTIONS = (
    "aws-actions/configure-aws-credentials",
    "google-github-actions/auth",
)
