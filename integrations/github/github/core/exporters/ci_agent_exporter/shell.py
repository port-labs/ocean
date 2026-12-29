"""Read the commands in a ``run:`` step well enough to spot agent CLIs and scripts.

This is not a shell parser. ``parse_commands`` works in three stages:

1. Script lines: a backslash-newline is removed, a quoted string that spans
   several lines is joined into one line, and heredoc bodies are dropped
   because they are data, not commands (only the ``$(...)`` of an unquoted
   heredoc runs, so those are kept).
2. Commands: each line is split into simple commands on ``&&``, ``||``,
   ``;``, ``|`` and ``&``. Commands inside a double-quoted ``"$(...)"`` are
   read too.
3. Prefixes: leading ``VAR=value`` assignments (kept as the command's
   environment), shell keywords (``if``, ``do``...) and wrappers (``npx``,
   ``uv run``, ``timeout 30m``...) are removed, leaving the real command. A
   wrapper that changes directory (``uv run --directory d``) sets its ``cwd``.

Each command also records its subshell depth, so callers can tell that a
``cd`` inside ``( ... )`` does not apply to what follows.
``${{ ... }}`` expressions are kept as one token. Anything it cannot read is
skipped, never guessed.
"""

import re
import shlex
from dataclasses import dataclass, field
from posixpath import basename

_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "&", "(", ")", ";;", "|&"})
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_LINE_CONTINUATION = re.compile(r"\\\r?\n")
# ``<<'EOF'``, ``<<"EOF"`` or ``<<\EOF``: a heredoc whose body is not expanded.
_QUOTED_HEREDOC = re.compile(r"""<<-?\s*(?:["']|\\)""")
_HEREDOC_OPERATOR = "<<"
_GH_EXPRESSION = re.compile(r"\$\{\{.*?\}\}", re.DOTALL)
# ``${{ github.workspace }}`` is read as the shell variable it equals, so
# paths built from it stay readable.
_GH_WORKSPACE_EXPRESSION = re.compile(r"\$\{\{\s*github\.workspace\s*\}\}")
_GH_WORKSPACE_VARIABLE = "$GITHUB_WORKSPACE"
_GH_EXPRESSION_PLACEHOLDER = re.compile(r"__GHEXPR(\d+)__")
# Quoted strings may continue over this many lines before we give up.
_MAX_QUOTED_LINES = 50
# Shell keywords that may start a line in front of a command.
_SHELL_KEYWORDS = frozenset(
    {"if", "then", "else", "elif", "do", "while", "until", "!", "{"}
)


@dataclass(frozen=True)
class _Wrapper:
    """A command that runs the command written after its own arguments.

    ``subcommands``: when set, it only wraps through one of them (``npm exec
    x`` wraps ``x``, but ``npm test`` is npm itself). ``value_flags`` take a
    value (``npx -p pkg``); other options are skipped alone. ``positionals``
    are its own arguments before the command (``timeout 30m cmd``).
    ``directory_flags`` run the command in another directory (``uv run
    --directory d``).
    """

    subcommands: frozenset[str] = frozenset()
    value_flags: frozenset[str] = frozenset()
    positionals: int = 0
    directory_flags: frozenset[str] = frozenset()


_WRAPPERS: dict[str, _Wrapper] = {
    "npx": _Wrapper(value_flags=frozenset({"-p", "--package"})),
    "npm": _Wrapper(
        subcommands=frozenset({"exec", "x"}),
        value_flags=frozenset({"-p", "--package"}),
    ),
    "bunx": _Wrapper(),
    "sudo": _Wrapper(value_flags=frozenset({"-u", "--user", "-g", "--group"})),
    "exec": _Wrapper(),
    "env": _Wrapper(
        value_flags=frozenset({"-u", "--unset"}),
        directory_flags=frozenset({"-C", "--chdir"}),
    ),
    "time": _Wrapper(value_flags=frozenset({"-o", "--output", "-f", "--format"})),
    "timeout": _Wrapper(
        value_flags=frozenset({"-s", "--signal", "-k", "--kill-after"}),
        positionals=1,
    ),
    "nohup": _Wrapper(),
    "uv": _Wrapper(
        subcommands=frozenset({"run"}),
        value_flags=frozenset({"--with", "--from", "-p", "--python"}),
        directory_flags=frozenset({"--directory"}),
    ),
    "poetry": _Wrapper(subcommands=frozenset({"run"})),
    "pipenv": _Wrapper(subcommands=frozenset({"run"})),
    "pnpm": _Wrapper(
        subcommands=frozenset({"dlx", "exec"}),
        value_flags=frozenset({"--package"}),
    ),
    "yarn": _Wrapper(
        subcommands=frozenset({"dlx", "exec"}),
        value_flags=frozenset({"-p", "--package"}),
    ),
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


def parse_commands(run: str, depth: int = 0) -> list[Command]:
    """Split a ``run:`` script into simple commands with their environment.

    ``depth`` counts subshells: ``( ... )`` and ``$( ... )`` run one level
    deeper, so a ``cd`` inside them does not apply to what follows.
    """
    expressions = _GhExpressions()
    text = _GH_WORKSPACE_EXPRESSION.sub(_GH_WORKSPACE_VARIABLE, run)
    commands: list[Command] = []
    for line in _script_lines(expressions.protect(text)):
        for inner in _quoted_command_substitutions(line):
            commands.extend(parse_commands(expressions.restore(inner), depth + 1))
        line_commands, depth = _line_commands(line, expressions, depth)
        commands.extend(line_commands)
    return commands


def iter_commands(run: str) -> list[list[str]]:
    """Split a ``run:`` script into simple commands (lists of tokens)."""
    return [command.tokens for command in parse_commands(run)]


def command_name(token: str) -> str:
    """Executable or npm package name, without a path or ``@version``."""
    if token.startswith("@"):
        scope, _, rest = token[1:].partition("/")
        return f"@{scope}/{rest.split('@')[0]}" if rest else token
    return basename(token.split("@")[0])


class _GhExpressions:
    """Swaps ``${{ ... }}`` for placeholders so each stays one token."""

    def __init__(self) -> None:
        self._expressions: list[str] = []

    def protect(self, text: str) -> str:
        return _GH_EXPRESSION.sub(self._placeholder, text)

    def restore(self, text: str) -> str:
        return _GH_EXPRESSION_PLACEHOLDER.sub(
            lambda match: self._expressions[int(match.group(1))], text
        )

    def _placeholder(self, match: re.Match[str]) -> str:
        self._expressions.append(match.group(0))
        return f"__GHEXPR{len(self._expressions) - 1}__"


# --- stage 1: script lines ---------------------------------------------------


def _script_lines(run: str) -> list[str]:
    """The lines of a script as the shell reads them: quoted strings that span
    several lines joined, heredoc bodies dropped (keeping the substitutions of
    unquoted ones).

    A backslash-newline is removed, as the shell does: ``cla\\<newline>ude``
    is ``claude``.
    """
    lines = _LINE_CONTINUATION.sub("", run).splitlines()
    script_lines: list[str] = []
    index = 0
    while index < len(lines):
        line, index = _join_quoted_lines(lines, index)
        script_lines.append(line)
        terminator = _heredoc_terminator(line)
        body_end = _heredoc_end(lines, index, terminator) if terminator else None
        if body_end is None:
            continue
        if not _QUOTED_HEREDOC.search(line):
            script_lines.extend(_heredoc_command_substitutions(lines[index:body_end]))
        index = body_end + 1
    return script_lines


def _join_quoted_lines(lines: list[str], start: int) -> tuple[str, int]:
    """The line at ``start``, joined with the next ones while a quoted string
    is still open, and the index of the line after it.

    If the quote never closes, the line is kept alone.
    """
    line = lines[start]
    if _tokenize(line) is not None:
        return line, start + 1
    joined = line
    for end in range(start + 1, min(len(lines), start + 1 + _MAX_QUOTED_LINES)):
        joined += "\n" + lines[end]
        if _tokenize(joined) is not None:
            return joined, end + 1
    return line, start + 1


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
        return word.lstrip("-") or None
    return None


def _heredoc_end(lines: list[str], start: int, terminator: str) -> int | None:
    """Index of the heredoc's terminator line, or None if it never ends.

    A heredoc that never ends is more likely a misreading, so the lines after
    it are still read as commands.
    """
    for index in range(start, len(lines)):
        if lines[index].strip() == terminator:
            return index
    return None


# --- stage 2: commands -------------------------------------------------------


def _line_commands(
    line: str, expressions: _GhExpressions, depth: int
) -> tuple[list[Command], int]:
    """The simple commands on one script line, and the subshell depth after it."""
    tokens = _tokenize(line)
    if tokens is None:
        # Quotes never closed: fall back to words, without stray quotes.
        tokens = [word.strip("\"'") for word in line.split()]
    commands: list[Command] = []
    for segment, separator in _split_on_separators(tokens):
        command, env, cwd = _strip_prefixes(segment)
        if command:
            commands.append(
                Command(
                    tokens=[expressions.restore(token) for token in command],
                    env={
                        name: expressions.restore(value) for name, value in env.items()
                    },
                    cwd=expressions.restore(cwd) if cwd else None,
                    depth=depth,
                )
            )
        depth = _depth_after(separator, depth)
    return commands, depth


def _tokenize(text: str) -> list[str] | None:
    """Shell words and operators of ``text``, or None if a quote is not closed."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return None


def _split_on_separators(tokens: list[str]) -> list[tuple[list[str], str | None]]:
    """Split tokens on ``&&``, ``||``, ``;``, ``|``... into simple commands,
    each with the separator that ends it (None for the last one)."""
    segments: list[tuple[list[str], str | None]] = []
    current: list[str] = []
    for token in tokens:
        if token in _COMMAND_SEPARATORS:
            segments.append((current, token))
            current = []
        elif token:
            current.append(token)
    segments.append((current, None))
    return segments


def _depth_after(separator: str | None, depth: int) -> int:
    """Subshell depth after a separator: ``(`` opens one and ``)`` closes it."""
    if separator == "(":
        return depth + 1
    if separator == ")" and depth > 0:
        return depth - 1
    return depth


def _quoted_command_substitutions(line: str) -> list[str]:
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


def _heredoc_command_substitutions(body: list[str]) -> list[str]:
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


# --- stage 3: prefixes -------------------------------------------------------


def _strip_prefixes(
    tokens: list[str],
) -> tuple[list[str], dict[str, str], str | None]:
    """Drop ``VAR=value`` assignments, shell keywords and wrapper commands in
    front of a command.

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
        elif token in _SHELL_KEYWORDS:
            index += 1
        else:
            wrapped = _skip_wrapper(tokens, index)
            if wrapped is None:
                break
            index, wrapper_cwd = wrapped
            cwd = wrapper_cwd or cwd
    return tokens[index:], env, cwd


def _skip_wrapper(tokens: list[str], index: int) -> tuple[int, str | None] | None:
    """If ``tokens[index]`` is a wrapper, the index of the command it wraps
    and the directory it runs it in.

    None when it is not a wrapper here (``npm test``).
    """
    wrapper = _WRAPPERS.get(tokens[index])
    if wrapper is None:
        return None
    index += 1
    if wrapper.subcommands:
        if index >= len(tokens) or tokens[index] not in wrapper.subcommands:
            return None
        index += 1
    return _skip_wrapper_args(wrapper, tokens, index)


def _skip_wrapper_args(
    wrapper: _Wrapper, tokens: list[str], index: int
) -> tuple[int, str | None]:
    """Index of the first token after a wrapper's own options and arguments,
    and the directory one of them names (``--directory d``, ``-C=d``)."""
    cwd: str | None = None
    positionals = wrapper.positionals
    while index < len(tokens):
        arg = tokens[index]
        name, has_inline, inline = arg.partition("=")
        if name in wrapper.directory_flags:
            cwd = inline if has_inline else _token_at(tokens, index + 1)
            index += 1 if has_inline else 2
        elif arg in wrapper.value_flags:
            index += 2
        elif arg.startswith("-"):
            index += 1
        elif positionals:
            positionals -= 1
            index += 1
        else:
            break
    return index, cwd


def _token_at(tokens: list[str], index: int) -> str | None:
    return tokens[index] if index < len(tokens) else None
