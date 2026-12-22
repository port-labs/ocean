"""Vendor agent CLIs run headless from a ``run:`` step, and how to read them.

Each CLI is described by an ``AgentCliSignature``. ``match_agent_cli`` says
whether a command (already split by ``shell.parse_commands``) runs one of them
headless, and ``cli_prompt`` / ``flag_value`` read its arguments.
"""

from dataclasses import dataclass

from github.core.exporters.ci_agent_exporter.shell import command_name


@dataclass(frozen=True)
class AgentCliSignature:
    """A vendor agent CLI run headless from a ``run:`` step.

    ``commands`` are executable names (or the npm package run through ``npx``).
    The command only counts as an agent run when it is headless: one of
    ``headless_args`` is on the command line, so ``npm install -g
    @anthropic-ai/claude-code`` or ``claude --version`` are not agents. When
    ``headless_subcommand`` is set, ``headless_args`` are subcommands instead
    (``codex exec``) and must be the first positional argument.

    Where the prompt is:
    - ``prompt_in_headless_flag``: the headless flag's value (``gemini -p "..."``).
    - ``headless_subcommand``: the positional after the subcommand
      (``codex exec "..."``).
    - otherwise: the first positional argument (``claude -p --model m "..."``).

    ``value_flags`` take one value and ``variadic_flags`` take every value up
    to the next option, so neither value is mistaken for the prompt.
    """

    provider: str
    vendor: str
    commands: frozenset[str]
    headless_args: frozenset[str]
    headless_subcommand: bool = False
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
        headless_subcommand=True,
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


def match_agent_cli(command: list[str], job_text: str) -> AgentCliSignature | None:
    """Return the agent CLI a command runs headless, if any.

    ``job_text`` is the job's serialized content, used to confirm a generic
    executable name (Cursor's ``agent``) against Cursor-specific evidence.
    """
    name = command_name(command[0])
    for signature in AGENT_CLIS:
        if name not in signature.commands or not _is_headless(signature, command[1:]):
            continue
        if name == CURSOR_GENERIC_COMMAND and not _has_cursor_evidence(job_text):
            continue
        return signature
    return None


def cli_prompt(signature: AgentCliSignature, command: list[str]) -> str | None:
    """The prompt passed on the command line, as written in the workflow."""
    args = command[1:]
    if signature.prompt_in_headless_flag:
        return flag_value(args, *signature.headless_args)
    positionals = _positional_args(signature, args)
    # ``codex [options] exec [options] PROMPT``: skip the subcommand.
    prompt_index = 1 if signature.headless_subcommand else 0
    return positionals[prompt_index] if len(positionals) > prompt_index else None


def flag_value(args: list[str], *flags: str) -> str | None:
    """Value of the first ``--flag value`` / ``--flag=value`` found."""
    for index, token in enumerate(args):
        name, has_inline, inline = token.partition("=")
        if name not in flags:
            continue
        if has_inline:
            return inline or None
        if index + 1 < len(args) and not args[index + 1].startswith("-"):
            return args[index + 1]
    return None


def _is_headless(signature: AgentCliSignature, args: list[str]) -> bool:
    if signature.headless_subcommand:
        positionals = _positional_args(signature, args)
        return bool(positionals) and positionals[0] in signature.headless_args
    return any(_flag_name(arg) in signature.headless_args for arg in args)


def _has_cursor_evidence(job_text: str) -> bool:
    return any(evidence in job_text for evidence in CURSOR_EVIDENCE)


def _flag_name(arg: str) -> str:
    """``--prompt=x`` -> ``--prompt``; other arguments unchanged."""
    return arg.partition("=")[0] if arg.startswith("--") else arg


def _positional_args(signature: AgentCliSignature, args: list[str]) -> list[str]:
    """Positional arguments, skipping the values of options that take one."""
    value_flags = signature.value_flags
    if signature.prompt_in_headless_flag:
        value_flags = value_flags | signature.headless_args
    positionals: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            positionals.extend(args[index:])
            break
        if not arg.startswith("-") or arg == "-":
            positionals.append(arg)
        elif "=" in arg:
            continue
        elif arg in signature.variadic_flags:
            index = _skip_option_values(args, index)
        elif arg in value_flags:
            index += 1
    return positionals


def _skip_option_values(args: list[str], index: int) -> int:
    """Index of the next option after the values starting at ``index``."""
    while index < len(args) and not args[index].startswith("-"):
        index += 1
    return index
