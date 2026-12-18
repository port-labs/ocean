"""Read the commands in a ``run:`` step well enough to spot agent CLIs and scripts.

This is not a shell parser. It splits each line into simple commands on
``&&``, ``||``, ``;``, ``|`` and ``&``, drops leading ``VAR=value``
assignments and wrappers such as ``npx`` or ``uv run``, and returns the
remaining tokens. ``${{ ... }}`` expressions are kept as one token, quoted
strings may span lines, and heredoc bodies are skipped because they are
data, not commands. Anything it cannot read is skipped, never guessed.
"""

import re
import shlex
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
_EXPRESSION = re.compile(r"\$\{\{.*?\}\}", re.DOTALL)
_EXPRESSION_PLACEHOLDER = re.compile(r"__GHEXPR(\d+)__")
_WORKSPACE_EXPRESSION = re.compile(r"\$\{\{\s*github\.workspace\s*\}\}")
_WORKSPACE_PREFIXES = ("$GITHUB_WORKSPACE/", "${GITHUB_WORKSPACE}/")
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


def _tokenize(text: str) -> list[str] | None:
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return None


def _strip_prefixes(tokens: list[str]) -> list[str]:
    """Drop ``VAR=value`` assignments and wrapper commands in front of a command."""
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if _ASSIGNMENT.match(token) or token in _SHELL_KEYWORDS:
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
        positionals = _WRAPPER_POSITIONALS.get(token, 0)
        while index < len(tokens):
            arg = tokens[index]
            if arg in wrapper_args or arg == "--":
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
    return tokens[index:]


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


def _substitutions(token: str) -> list[str]:
    """Commands inside the ``$(...)`` of a token (``"$(claude -p x)"``).

    Backticks are left alone: once quotes are removed, Markdown such as
    ``'run `claude -p` locally'`` cannot be told apart from a substitution.
    """
    inner: list[str] = []
    start = token.find("$(")
    while start != -1:
        depth, index = 0, start + 1
        while index < len(token):
            if token[index] == "(":
                depth += 1
            elif token[index] == ")":
                depth -= 1
                if depth == 0:
                    break
            index += 1
        inner.append(token[start + 2 : index])
        start = token.find("$(", index)
    return inner


def _logical_lines(run: str) -> list[str]:
    """Lines of a script, joining quoted strings that span several lines and
    dropping heredoc bodies."""
    lines = _LINE_CONTINUATION.sub(" ", run).splitlines()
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
                index = end + 1
    return logical


def iter_commands(run: str) -> list[list[str]]:
    """Split a ``run:`` script into simple commands (lists of tokens)."""
    expressions: list[str] = []

    def protect(match: re.Match[str]) -> str:
        expressions.append(match.group(0))
        return f"__GHEXPR{len(expressions) - 1}__"

    def restore(token: str) -> str:
        return _EXPRESSION_PLACEHOLDER.sub(
            lambda match: expressions[int(match.group(1))], token
        )

    text = _EXPRESSION.sub(protect, _WORKSPACE_EXPRESSION.sub("$GITHUB_WORKSPACE", run))
    commands: list[list[str]] = []
    for line in _logical_lines(text):
        tokens = _tokenize(line)
        if tokens is None:
            # Quotes never closed: fall back to words, without stray quotes.
            tokens = [word.strip("\"'") for word in line.split()]
        for token in tokens:
            if "$(" in token:
                for inner in _substitutions(restore(token)):
                    commands.extend(iter_commands(inner))
        current: list[str] = []
        for token in tokens + [";"]:
            if token in _OPERATORS:
                command = _strip_prefixes(current)
                if command:
                    commands.append([restore(t) for t in command])
                current = []
            elif token:
                current.append(token)
    return commands


def command_name(token: str) -> str:
    """Executable or npm package name, without a path or ``@version``."""
    if token.startswith("@"):
        scope, _, rest = token[1:].partition("/")
        return f"@{scope}/{rest.split('@')[0]}" if rest else token
    return basename(token.split("@")[0])


def _first_positional(args: list[str]) -> str | None:
    return next((arg for arg in args if not arg.startswith("-")), None)


def _is_headless(signature: AgentCliSignature, args: list[str]) -> bool:
    if signature.provider == "codex-cli":
        # ``codex exec`` is a subcommand, not a flag.
        return _first_positional(args) in signature.headless_args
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
    if signature.provider == "codex-cli":
        subcommand = _first_positional(args)
        if subcommand is None:
            return None
        return _first_positional(args[args.index(subcommand) + 1 :])
    for index, arg in enumerate(args):
        name, has_inline, inline = arg.partition("=")
        if arg.startswith("--") and has_inline and name in signature.headless_args:
            return inline or None
        if arg in signature.headless_args and index + 1 < len(args):
            following = args[index + 1]
            return None if following.startswith("-") else following
    return None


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


def _without_workspace(token: str) -> str:
    """``$GITHUB_WORKSPACE/scripts/a.mjs`` -> ``scripts/a.mjs``."""
    for prefix in _WORKSPACE_PREFIXES:
        if token.startswith(prefix):
            return token[len(prefix) :]
    return token


def script_argument(command: list[str]) -> str | None:
    """The repository script a command executes (``node scripts/agent.mjs``).

    Returns None for inline code (``python -c``, ``node -e``), modules
    (``python -m``) and paths built from expressions or variables.
    """
    command = [_without_workspace(token) for token in command]
    name = command_name(command[0])
    if command[0].endswith(SCRIPT_EXTENSIONS):
        candidate: str | None = command[0]
    elif name in SCRIPT_RUNNERS or _PYTHON_RUNNER.fullmatch(name):
        stop_flags = (
            _PYTHON_NON_SCRIPT_FLAGS
            if name.startswith("python")
            else _NODE_NON_SCRIPT_FLAGS
        )
        candidate = None
        for arg in command[1:]:
            if arg in stop_flags:
                return None
            if arg.startswith("-") or arg in _SCRIPT_SUBCOMMANDS:
                continue
            if arg.endswith(SCRIPT_EXTENSIONS):
                candidate = arg
                break
    else:
        return None
    if not candidate or "$" in candidate or "{{" in candidate:
        return None
    return candidate
