"""Read the commands in a ``run:`` step well enough to spot agent CLIs and scripts.

This is not a shell parser. It splits each line into simple commands on
``&&``, ``||``, ``;``, ``|`` and ``&``, drops leading ``VAR=value``
assignments (kept as the command's environment) and wrappers such as ``npx``
or ``uv run``, and returns the remaining tokens. ``${{ ... }}`` expressions
are kept as one token, quoted strings may span lines, and heredoc bodies are
skipped because they are data, not commands (only the ``$(...)`` of an
unquoted heredoc runs). Anything it cannot read is skipped, never guessed.
"""

import re
import shlex
from dataclasses import dataclass, field
from posixpath import basename

from github.core.exporters.ci_agent_exporter.constants import (
    AGENT_CLIS,
    COMMAND_WRAPPERS,
    CURSOR_EVIDENCE,
    CURSOR_GENERIC_COMMAND,
    SCRIPT_EXTENSIONS,
    SCRIPT_RUNNERS,
    SUBCOMMAND_WRAPPERS,
    AgentCliSignature,
)

_OPERATORS = frozenset({"&&", "||", ";", "|", "&", "(", ")", ";;", "|&"})
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_LINE_CONTINUATION = re.compile(r"\\\r?\n")
# ``<<'EOF'``, ``<<"EOF"`` or ``<<\EOF``: a heredoc whose body is not expanded.
_QUOTED_HEREDOC = re.compile(r"""<<-?\s*(?:["']|\\)""")
_EXPRESSION = re.compile(r"\$\{\{.*?\}\}", re.DOTALL)
_EXPRESSION_PLACEHOLDER = re.compile(r"__GHEXPR(\d+)__")
_WORKSPACE_EXPRESSION = re.compile(r"\$\{\{\s*github\.workspace\s*\}\}")
_WORKSPACE_PREFIXES = ("$GITHUB_WORKSPACE/", "${GITHUB_WORKSPACE}/")
# Scripts named from the checkout root keep this prefix, so callers resolve
# them from the root rather than the working directory.
WORKSPACE_ROOT_PREFIX = "$GITHUB_WORKSPACE/"
_HEREDOC_OPERATOR = "<<"
# Quoted strings may continue over this many lines before we give up.
_MAX_QUOTED_LINES = 50
# Wrapper flags that take a value (``npx -p pkg``, ``sudo -u user``), per
# wrapper: ``-p`` takes a package for npx but is a plain switch for ``time``.
_WRAPPER_VALUE_FLAGS: dict[str, frozenset[str]] = {
    "npx": frozenset({"-p", "--package"}),
    "npm": frozenset({"-p", "--package"}),
    "pnpm": frozenset({"--package"}),
    "yarn": frozenset({"-p", "--package"}),
    "sudo": frozenset({"-u", "--user", "-g", "--group"}),
    "env": frozenset({"-u", "--unset", "-C", "--chdir"}),
    "time": frozenset({"-o", "--output", "-f", "--format"}),
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
    "uv": frozenset({"--with", "--from", "-p", "--python", "--directory"}),
}
# Wrapper flags that run the command in another directory.
_WRAPPER_DIRECTORY_FLAGS: dict[str, frozenset[str]] = {
    "uv": frozenset({"--directory"}),
    "env": frozenset({"-C", "--chdir"}),
}
# Wrappers followed by positional arguments of their own (``timeout 30m``).
_WRAPPER_POSITIONALS = {"timeout": 1}
# Shell keywords that may start a line in front of a command.
_SHELL_KEYWORDS = frozenset(
    {"if", "then", "else", "elif", "do", "while", "until", "!", "{"}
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


@dataclass
class Command:
    """One simple command: its tokens and the ``VAR=value`` set in front of it."""

    tokens: list[str]
    env: dict[str, str] = field(default_factory=dict)
    # Directory a wrapper runs the command in (``uv run --directory d``).
    cwd: str | None = None
    # Subshell nesting: ``(cd d && x)`` runs ``x`` one level deep.
    depth: int = 0


def _tokenize(text: str) -> list[str] | None:
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return None


def _strip_prefixes(
    tokens: list[str],
) -> tuple[list[str], dict[str, str], str | None]:
    """Drop ``VAR=value`` assignments and wrapper commands in front of a command.

    Returns the command, the assignments (its environment) and the directory
    a wrapper runs it in.
    """
    env: dict[str, str] = {}
    cwd: str | None = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if _ASSIGNMENT.match(token):
            name, _, value = token.partition("=")
            env[name] = value
            index += 1
            continue
        if token in _SHELL_KEYWORDS:
            index += 1
            continue
        wrapper_args = COMMAND_WRAPPERS.get(token)
        if wrapper_args is None:
            break
        if token in SUBCOMMAND_WRAPPERS and (
            index + 1 >= len(tokens) or tokens[index + 1] not in wrapper_args
        ):
            break
        index += 1
        value_flags = _WRAPPER_VALUE_FLAGS.get(token, frozenset())
        directory_flags = _WRAPPER_DIRECTORY_FLAGS.get(token, frozenset())
        positionals = _WRAPPER_POSITIONALS.get(token, 0)
        while index < len(tokens):
            arg = tokens[index]
            name, has_inline, inline = arg.partition("=")
            if name in directory_flags:
                cwd = inline if has_inline else _at(tokens, index + 1)
                index += 1 if has_inline else 2
            elif arg in wrapper_args or arg == "--":
                index += 1
            elif arg in value_flags:
                index += 2
            elif arg.startswith("-"):
                index += 1
            elif positionals:
                positionals -= 1
                index += 1
            else:
                break
    return tokens[index:], env, cwd


def _at(tokens: list[str], index: int) -> str | None:
    return tokens[index] if index < len(tokens) else None


def _heredoc_terminator(line: str) -> str | None:
    """The terminator of a heredoc started on this line (``<<EOF``, ``<<-'EOF'``).

    Read from tokens, so ``<<`` inside quotes (``python -c "1 << n"``) and the
    ``<<<`` here-string are not heredocs.
    """
    tokens = _tokenize(line)
    if not tokens:
        return None
    for index, token in enumerate(tokens[:-1]):
        if token != _HEREDOC_OPERATOR:
            continue
        word = tokens[index + 1]
        if word == "-" and index + 2 < len(tokens):
            word = tokens[index + 2]
        word = word.lstrip("-")
        return word or None
    return None


def _substitutions(line: str) -> list[str]:
    """Commands inside ``"$(...)"`` on a line (``OUT="$(claude -p x)"``).

    Only double-quoted substitutions: an unquoted ``$(...)`` is already split
    into commands by the tokenizer, and inside single quotes it is plain text
    that the shell does not run. Backticks are left alone, since Markdown in
    a message (``'run `claude -p` locally'``) looks the same.
    """
    found: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(line):
        char = line[index]
        if char == "\\" and quote != "'":
            index += 2
            continue
        if char in "'\"" and quote in (None, char):
            quote = None if quote == char else char
        elif quote == '"' and line.startswith("$(", index):
            end = _closing_parenthesis(line, index + 1)
            found.append(line[index + 2 : end])
            index = end
        index += 1
    return found


def _heredoc_substitutions(body: list[str]) -> list[str]:
    """Commands inside the ``$(...)`` of an unquoted heredoc body, which the
    shell expands (quotes are plain text there; ``\\$(`` is escaped)."""
    found: list[str] = []
    for line in body:
        start = line.find("$(")
        while start != -1:
            if start == 0 or line[start - 1] != "\\":
                end = _closing_parenthesis(line, start + 1)
                found.append(line[start + 2 : end])
            start = line.find("$(", start + 2)
    return found


def _closing_parenthesis(text: str, start: int) -> int:
    """Index of the ``)`` closing the ``(`` at ``start`` (or the end of text)."""
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            depth -= 1
            if depth == 0:
                return index
    return len(text)


def _logical_lines(run: str) -> list[str]:
    """Lines of a script, joining quoted strings that span several lines and
    dropping heredoc bodies (keeping the substitutions of unquoted ones).

    A backslash-newline is removed, as the shell does: ``cla\\<newline>ude``
    is ``claude``.
    """
    lines = _LINE_CONTINUATION.sub("", run).splitlines()
    logical: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if _tokenize(line) is None:
            # Re-join a quoted string that continues on the next lines, the
            # way the shell would; if the quote never closes, keep the line.
            joined, end = line, index
            while end < len(lines) and end - index < _MAX_QUOTED_LINES:
                joined += "\n" + lines[end]
                end += 1
                if _tokenize(joined) is not None:
                    line, index = joined, end
                    break
        logical.append(line)
        terminator = _heredoc_terminator(line)
        if terminator:
            end = index
            while end < len(lines) and lines[end].strip() != terminator:
                end += 1
            # A heredoc that never ends is more likely a misreading: keep going.
            if end < len(lines):
                if not _QUOTED_HEREDOC.search(line):
                    logical.extend(_heredoc_substitutions(lines[index:end]))
                index = end + 1
    return logical


def iter_commands(run: str) -> list[list[str]]:
    """Split a ``run:`` script into simple commands (lists of tokens)."""
    return [command.tokens for command in parse_commands(run)]


def parse_commands(run: str, depth: int = 0) -> list[Command]:
    """Split a ``run:`` script into simple commands with their environment.

    ``depth`` counts subshells: ``( ... )`` and ``$( ... )`` run one level
    deeper, so a ``cd`` inside them does not apply to what follows.
    """
    expressions: list[str] = []

    def protect(match: re.Match[str]) -> str:
        expressions.append(match.group(0))
        return f"__GHEXPR{len(expressions) - 1}__"

    def restore(token: str) -> str:
        return _EXPRESSION_PLACEHOLDER.sub(
            lambda match: expressions[int(match.group(1))], token
        )

    text = _EXPRESSION.sub(protect, _WORKSPACE_EXPRESSION.sub("$GITHUB_WORKSPACE", run))
    commands: list[Command] = []
    for line in _logical_lines(text):
        tokens = _tokenize(line)
        if tokens is None:
            # Quotes never closed: fall back to words, without stray quotes.
            tokens = [word.strip("\"'") for word in line.split()]
        for inner in _substitutions(line):
            commands.extend(parse_commands(restore(inner), depth + 1))
        current: list[str] = []
        for token in tokens + [";"]:
            if token in _OPERATORS:
                command, env, cwd = _strip_prefixes(current)
                if command:
                    commands.append(
                        Command(
                            tokens=[restore(t) for t in command],
                            env={k: restore(v) for k, v in env.items()},
                            cwd=restore(cwd) if cwd else None,
                            depth=depth,
                        )
                    )
                current = []
                if token == "(":
                    depth += 1
                elif token == ")" and depth > 0:
                    depth -= 1
            elif token:
                current.append(token)
    return commands


def command_name(token: str) -> str:
    """Executable or npm package name, without a path or ``@version``."""
    if token.startswith("@"):
        scope, _, rest = token[1:].partition("/")
        return f"@{scope}/{rest.split('@')[0]}" if rest else token
    return basename(token.split("@")[0])


def _positionals(signature: AgentCliSignature, args: list[str]) -> list[str]:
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
            while index < len(args) and not args[index].startswith("-"):
                index += 1
        elif arg in value_flags:
            index += 1
    return positionals


def _is_headless(signature: AgentCliSignature, args: list[str]) -> bool:
    if signature.provider == "codex-cli":
        # ``codex exec`` is a subcommand, not a flag.
        positionals = _positionals(signature, args)
        return bool(positionals) and positionals[0] in signature.headless_args
    return any(_flag_name(arg) in signature.headless_args for arg in args)


def _flag_name(arg: str) -> str:
    """``--prompt=x`` -> ``--prompt``; other arguments unchanged."""
    return arg.partition("=")[0] if arg.startswith("--") else arg


def match_agent_cli(command: list[str], job_text: str) -> AgentCliSignature | None:
    """Return the agent CLI a command runs in headless mode, if any.

    ``job_text`` is the job's serialized content, used to confirm a generic
    executable name (Cursor's ``agent``) against Cursor-specific evidence.
    """
    name = command_name(command[0])
    for signature in AGENT_CLIS:
        if name not in signature.commands or not _is_headless(signature, command[1:]):
            continue
        if name == CURSOR_GENERIC_COMMAND and not any(
            evidence in job_text for evidence in CURSOR_EVIDENCE
        ):
            continue
        return signature
    return None


def cli_prompt(signature: AgentCliSignature, command: list[str]) -> str | None:
    """The prompt passed on the command line, as written in the workflow."""
    args = command[1:]
    if signature.prompt_in_headless_flag:
        return flag_value(args, *signature.headless_args)
    positionals = _positionals(signature, args)
    if signature.provider == "codex-cli":
        # ``codex [options] exec [options] PROMPT``
        return positionals[1] if len(positionals) > 1 else None
    return positionals[0] if positionals else None


def flag_value(command: list[str], *flags: str) -> str | None:
    """Value of the first ``--flag value`` / ``--flag=value`` found."""
    for index, token in enumerate(command):
        name, has_inline, inline = token.partition("=")
        if name in flags:
            if has_inline:
                return inline or None
            if index + 1 < len(command) and not command[index + 1].startswith("-"):
                return command[index + 1]
    return None


def _rooted(token: str) -> str:
    """``${GITHUB_WORKSPACE}/a.mjs`` -> ``$GITHUB_WORKSPACE/a.mjs``."""
    for prefix in _WORKSPACE_PREFIXES:
        if token.startswith(prefix):
            return WORKSPACE_ROOT_PREFIX + token[len(prefix) :]
    return token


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
    elif name in SCRIPT_RUNNERS or _PYTHON_RUNNER.fullmatch(name):
        stop_flags = (
            _PYTHON_NON_SCRIPT_FLAGS
            if name.startswith("python")
            else _NODE_NON_SCRIPT_FLAGS
        )
        value_flags = _RUNNER_VALUE_FLAGS.get(name, frozenset())
        candidate = None
        args = iter(command[1:])
        for arg in args:
            if arg in stop_flags:
                return None
            if arg in value_flags:
                next(args, None)
                continue
            if arg.startswith("-") or arg in _SCRIPT_SUBCOMMANDS:
                continue
            if arg.endswith(SCRIPT_EXTENSIONS):
                candidate = arg
                break
    else:
        return None
    if not candidate:
        return None
    unrooted = candidate.removeprefix(WORKSPACE_ROOT_PREFIX)
    if "$" in unrooted or "{{" in unrooted:
        return None
    return candidate
