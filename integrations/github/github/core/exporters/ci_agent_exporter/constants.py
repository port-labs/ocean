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
# ``trigger``: the workflow only hands work to an agent hosted by GitHub
# (for example by assigning an issue to the Copilot coding agent).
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


@dataclass(frozen=True)
class AgentCliSignature:
    """A vendor agent CLI run headless from a ``run:`` step.

    ``commands`` are executable names (or the npm package run through ``npx``);
    the command only counts as an agent run when one of ``headless_args`` is on
    the command line, so ``npm install -g @anthropic-ai/claude-code`` or
    ``claude --version`` are not agents. ``prompt_in_headless_flag`` means the
    headless flag takes the prompt (``gemini -p "..."``); otherwise the prompt
    is the first positional argument (``claude -p --model m "..."``).
    ``value_flags`` take one value and ``variadic_flags`` take every value up
    to the next option, so neither value is mistaken for the prompt.
    """

    provider: str
    vendor: str
    commands: frozenset[str]
    headless_args: frozenset[str]
    prompt_in_headless_flag: bool = False
    value_flags: frozenset[str] = frozenset()
    variadic_flags: frozenset[str] = frozenset()


AGENT_CLIS: tuple[AgentCliSignature, ...] = (
    AgentCliSignature(
        provider="claude-cli",
        vendor="anthropic",
        commands=frozenset({"claude", "@anthropic-ai/claude-code"}),
        headless_args=frozenset({"-p", "--print"}),
        value_flags=frozenset(
            {
                "--model",
                "--fallback-model",
                "--output-format",
                "--input-format",
                "--max-turns",
                "--permission-mode",
                "--permission-prompt-tool",
                "--system-prompt",
                "--system-prompt-file",
                "--append-system-prompt",
                "--settings",
                "--setting-sources",
                "--session-id",
                "-r",
                "--resume",
                "--agents",
            }
        ),
        variadic_flags=frozenset(
            {
                "--allowedTools",
                "--allowed-tools",
                "--disallowedTools",
                "--disallowed-tools",
                "--tools",
                "--mcp-config",
                "--add-dir",
                "--plugin-dir",
                "--betas",
            }
        ),
    ),
    AgentCliSignature(
        provider="codex-cli",
        vendor="openai",
        commands=frozenset({"codex", "@openai/codex"}),
        headless_args=frozenset({"exec", "e"}),
        value_flags=frozenset(
            {
                "-m",
                "--model",
                "-c",
                "--config",
                "-p",
                "--profile",
                "-s",
                "--sandbox",
                "-a",
                "--ask-for-approval",
                "-C",
                "--cd",
                "-i",
                "--image",
                "-o",
                "--output-last-message",
                "--output-schema",
                "--color",
                "--add-dir",
                "--local-provider",
            }
        ),
    ),
    AgentCliSignature(
        provider="gemini-cli",
        vendor="google",
        commands=frozenset({"gemini", "@google/gemini-cli"}),
        headless_args=frozenset({"-p", "--prompt"}),
        prompt_in_headless_flag=True,
        value_flags=frozenset(
            {"-m", "--model", "-o", "--output-format", "--approval-mode"}
        ),
        variadic_flags=frozenset(
            {"--allowed-tools", "--allowed-mcp-server-names", "--include-directories"}
        ),
    ),
    AgentCliSignature(
        provider="copilot-cli",
        vendor="github",
        commands=frozenset({"copilot", "@github/copilot"}),
        headless_args=frozenset({"-p", "--prompt"}),
        prompt_in_headless_flag=True,
        value_flags=frozenset({"--model", "--log-level", "--log-dir"}),
        variadic_flags=frozenset(
            {"--allow-tool", "--deny-tool", "--add-dir", "--additional-mcp-config"}
        ),
    ),
    AgentCliSignature(
        provider="cursor-cli",
        vendor="cursor",
        commands=frozenset({"cursor-agent", "agent"}),
        headless_args=frozenset({"-p", "--print"}),
        value_flags=frozenset(
            {"-m", "--model", "--output-format", "--api-key", "--resume"}
        ),
    ),
)

# ``agent`` is a generic executable name, so the Cursor CLI installed as
# ``agent`` only counts when the job also shows Cursor evidence.
CURSOR_GENERIC_COMMAND = "agent"
CURSOR_EVIDENCE = ("CURSOR_API_KEY", "cursor.com/install")


@dataclass(frozen=True)
class AgentSdkSignature:
    """An agent SDK whose import in a script started by a ``run:`` step marks an agent."""

    provider: str
    vendor: str
    pattern: str


# Only imports of an agent loop count: a script that imports a model client for
# one call (``generateText``, ``anthropic``) is not an agent.
AGENT_SDKS: tuple[AgentSdkSignature, ...] = (
    AgentSdkSignature(
        provider="claude-agent-sdk",
        vendor="anthropic",
        pattern=(
            # import ... from / import(...) / require(...) of the package
            r"""(?:\bfrom|\bimport|\brequire)\s*\(?\s*["']@anthropic-ai/claude-agent-sdk(?:/[^"']*)?["']"""
            r"|^\s*(?:from|import)\s+claude_agent_sdk\b"
        ),
    ),
    AgentSdkSignature(
        provider="vercel-ai-sdk",
        vendor="vercel",
        pattern=(
            r"""\bimport\s*\{[^}]*\b(?:ToolLoopAgent|Experimental_Agent)\b[^}]*\}"""
            r"""\s*from\s*["']ai["']"""
            r"""|\{[^}]*\b(?:ToolLoopAgent|Experimental_Agent)\b[^}]*\}"""
            r"""\s*=\s*require\(\s*["']ai["']\s*\)"""
        ),
    ),
    AgentSdkSignature(
        provider="pydantic-ai",
        vendor="pydantic",
        # The ``Agent`` class, not a model client (``pydantic_ai.models.openai``).
        pattern=(
            r"^\s*from\s+pydantic_ai(?:\.agent)?\s+import\s+(?:\([^)]*|[^\n]*)\bAgent\b"
            r"|\bpydantic_ai\.Agent\b"
        ),
    ),
)

# Interpreters whose first file argument is the script they run.
SCRIPT_RUNNERS = frozenset(
    {"node", "tsx", "ts-node", "bun", "deno", "python", "python3"}
)
# Prefixes that wrap the real command (``uv run python x.py``, ``npx tsx x.ts``),
# with the arguments to skip after them.
COMMAND_WRAPPERS: dict[str, frozenset[str]] = {
    "npx": frozenset({"-y", "--yes"}),
    "npm": frozenset({"exec", "x"}),
    "bunx": frozenset(),
    "sudo": frozenset({"-E"}),
    "exec": frozenset(),
    "env": frozenset(),
    "time": frozenset(),
    "timeout": frozenset({"--foreground", "--preserve-status", "-v", "--verbose"}),
    "nohup": frozenset(),
    "uv": frozenset({"run"}),
    "poetry": frozenset({"run"}),
    "pipenv": frozenset({"run"}),
    "pnpm": frozenset({"dlx", "exec"}),
    "yarn": frozenset({"dlx", "exec"}),
}
# Wrappers that only wrap through one of their arguments: ``npm exec x`` wraps
# ``x`` but ``npm test`` is npm itself.
SUBCOMMAND_WRAPPERS = frozenset({"npm", "uv", "poetry", "pipenv", "pnpm", "yarn"})
SCRIPT_EXTENSIONS = (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".py")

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
