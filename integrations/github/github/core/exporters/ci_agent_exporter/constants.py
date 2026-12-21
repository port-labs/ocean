from dataclasses import dataclass
from typing import Literal

# Files the ``ci-agent`` kind reads when the mapping gives no paths: workflow
# files (gh-aw lock files included) and Copilot custom agent profiles.
DEFAULT_CI_AGENT_PATHS: list[str] = [
    ".github/workflows/*.yml",
    ".github/workflows/*.yaml",
    ".github/agents/*.md",
]

# Copilot custom agent profiles live in ``.github/agents/NAME.md``.
COPILOT_PROFILE_DIR_NAME = "agents"
# The workflow that prepares the Copilot coding agent's environment, and the
# job in it that GitHub runs; read to enrich the Copilot profiles.
COPILOT_SETUP_STEPS_PATH = ".github/workflows/copilot-setup-steps.yml"
COPILOT_SETUP_STEPS_JOB = "copilot-setup-steps"
# Longest prompt stored on an agent; longer ones are cut.
MAX_PROMPT_LENGTH = 10_000

# ``confirmed``: the workflow was parsed and the agent read from it.
# ``unconfirmed``: the workflow could not be parsed, but its text references a
# known agent action, so it is recorded with its path only.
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

# Provider and vendor recorded for a Copilot custom agent profile.
COPILOT_PROFILE_PROVIDER = "copilot-agent-profile"
COPILOT_PROFILE_VENDOR = "github"


# Claude Code (and so claude-code-action and the Agent SDK) reads its default
# model from this variable when no ``--model`` is given.
ANTHROPIC_MODEL_ENV = "ANTHROPIC_MODEL"

# GitHub Agentic Workflows (gh-aw): ``NAME.md`` compiled to ``NAME.lock.yml``.
# Provider recorded for a gh-aw agent.
GH_AW_PROVIDER = "gh-aw"
# A lock file is recognized by its steps using one of these gh-aw actions.
GH_AW_ACTION_PREFIXES = ("github/gh-aw-actions/", "github/gh-aw/", "githubnext/gh-aw/")
# Env var in the compiled agent job naming the engine (``claude``, ``codex``...).
GH_AW_ENGINE_ENV = "GH_AW_INFO_ENGINE_ID"
# The compiled job that runs the agent (the others prepare and publish).
GH_AW_AGENT_JOB = "agent"
# Suffix of compiled files; the source is the ``.md`` with the same name.
GH_AW_LOCK_SUFFIX = ".lock.yml"
# Engine gh-aw uses when the source names none.
GH_AW_DEFAULT_ENGINE = "copilot"
# Vendor of each gh-aw engine.
GH_AW_ENGINE_VENDORS: dict[str, str] = {
    "copilot": "github",
    "claude": "anthropic",
    "codex": "openai",
    "gemini": "google",
    "agy": "google",
}

# Provider and vendor recorded for a job that assigns an issue or PR to the
# Copilot coding agent.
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
# ``gh`` flags that take the logins to assign.
GH_ASSIGNEE_FLAGS = frozenset({"--add-assignee", "--assignee"})
# Commands whose arguments can carry an assignment request.
API_CLIENT_COMMANDS = frozenset({"gh", "curl"})
# GraphQL assignment (GitHub's documented way): one step looks up the
# ``copilot-swe-agent`` actor id, another runs one of these mutations.
COPILOT_BOT_LOGIN = "copilot-swe-agent"
COPILOT_GRAPHQL_ASSIGN_PATTERN = (
    r"\b(?:replaceActorsForAssignable|addAssigneesToAssignable)\b"
)

# Names of model API credentials, matched (case-insensitive) against a job's
# env keys and secret names. A job must reach a model before the scripts it
# runs are fetched (one API call each), or every ``node build.js`` in every
# workflow would cost one.
MODEL_CREDENTIAL_NAME_PATTERN = (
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
