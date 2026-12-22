"""Unit tests for splitting a ``run:`` script into commands (``shell.py``)."""

import pytest

from github.core.exporters.ci_agent_exporter.shell import (
    Command,
    command_name,
    iter_commands,
    parse_commands,
)


@pytest.mark.parametrize(
    "run, expected",
    [
        ("a && b; c | d", [["a"], ["b"], ["c"], ["d"]]),
        ("a || b & c |& d", [["a"], ["b"], ["c"], ["d"]]),
        ("(cd dir && make)", [["cd", "dir"], ["make"]]),
        ('echo "a && b"', [["echo", "a && b"]]),
        ("", []),
        ("\n\n", []),
    ],
)
def test_splits_on_command_separators(run: str, expected: list[list[str]]) -> None:
    assert iter_commands(run) == expected


class TestScriptLines:
    def test_backslash_newline_joins_without_space(self) -> None:
        assert iter_commands("cla\\\nude -p go") == [["claude", "-p", "go"]]
        assert iter_commands("x \\\n  --flag") == [["x", "--flag"]]

    def test_quoted_string_spans_lines(self) -> None:
        assert iter_commands('echo "one\ntwo"\nls') == [["echo", "one\ntwo"], ["ls"]]

    def test_unclosed_quote_does_not_swallow_later_lines(self) -> None:
        assert iter_commands('echo "oops\nclaude -p go') == [
            ["echo", "oops"],
            ["claude", "-p", "go"],
        ]

    def test_unclosed_quote_falls_back_to_words(self) -> None:
        assert iter_commands('echo "unbalanced') == [["echo", "unbalanced"]]


class TestHeredocs:
    def test_body_is_data(self) -> None:
        run = "cat <<EOF > f\nclaude -p go\nEOF\nnpm test"
        assert iter_commands(run) == [["cat", "<<", "EOF", ">", "f"], ["npm", "test"]]

    @pytest.mark.parametrize("opener", ["<<-EOF", "<< EOF", "<<'EOF'", '<<"EOF"'])
    def test_terminator_forms(self, opener: str) -> None:
        run = f"cat {opener}\nclaude -p go\nEOF\nls"
        assert iter_commands(run)[-1] == ["ls"]
        assert ["claude", "-p", "go"] not in iter_commands(run)

    def test_unquoted_body_runs_its_substitutions(self) -> None:
        run = "cat <<EOF\nResult: $(claude -p go)\nEOF"
        assert ["claude", "-p", "go"] in iter_commands(run)

    def test_escaped_substitution_in_body_is_text(self) -> None:
        run = "cat <<EOF\nRun \\$(claude -p go)\nEOF"
        assert ["claude", "-p", "go"] not in iter_commands(run)

    def test_quoted_body_substitutions_are_text(self) -> None:
        run = "cat <<'EOF'\nRun $(claude -p go)\nEOF"
        assert ["claude", "-p", "go"] not in iter_commands(run)

    def test_heredoc_that_never_ends_hides_nothing(self) -> None:
        run = "cat <<EOF > f\nhello\nclaude -p go"
        assert ["claude", "-p", "go"] in iter_commands(run)

    @pytest.mark.parametrize("line", ['python -c "print(1 << n)"', 'grep x <<< "$A"'])
    def test_not_heredocs(self, line: str) -> None:
        assert iter_commands(f"{line}\nclaude -p go")[-1] == ["claude", "-p", "go"]


class TestCommandSubstitutions:
    @pytest.mark.parametrize(
        "run",
        [
            'OUT="$(claude -p go)"',
            'echo "$(claude -p go)"',
            'echo "$(echo "$(claude -p go)")"',
        ],
    )
    def test_double_quoted_substitution_runs(self, run: str) -> None:
        assert ["claude", "-p", "go"] in iter_commands(run)

    @pytest.mark.parametrize(
        "run",
        [
            "echo '$(claude -p go)'",
            "echo 'run `claude -p go` locally'",
            'echo "\\$(claude -p go)"',
        ],
    )
    def test_text_that_only_looks_like_a_substitution(self, run: str) -> None:
        assert ["claude", "-p", "go"] not in iter_commands(run)


class TestPrefixes:
    def test_assignments_become_the_environment(self) -> None:
        assert parse_commands("FOO=1 BAR=x claude -p go") == [
            Command(tokens=["claude", "-p", "go"], env={"FOO": "1", "BAR": "x"})
        ]

    @pytest.mark.parametrize(
        "run",
        [
            "if claude -p go; then exit 1; fi",
            "if ! claude -p go; then exit 1; fi",
            "while claude -p go; do sleep 1; done",
            "{ claude -p go; }",
        ],
    )
    def test_shell_keywords_are_dropped(self, run: str) -> None:
        assert iter_commands(run)[0] == ["claude", "-p", "go"]

    @pytest.mark.parametrize(
        "run",
        [
            "npx -y claude -p go",
            "npx -p @anthropic-ai/claude-code claude -p go",
            "npm exec -- claude -p go",
            "npm x claude -p go",
            "bunx claude -p go",
            "sudo -E -u runner claude -p go",
            "exec claude -p go",
            "env -i HOME=/tmp claude -p go",
            "time -p claude -p go",
            "timeout 30m claude -p go",
            "timeout -k 10s 30m claude -p go",
            "nohup claude -p go",
            "uv run --with x claude -p go",
            "poetry run claude -p go",
            "pipenv run claude -p go",
            "pnpm dlx claude -p go",
            "yarn exec claude -p go",
            "sudo env FOO=1 timeout 5m claude -p go",
        ],
    )
    def test_wrappers_are_dropped(self, run: str) -> None:
        assert iter_commands(run) == [["claude", "-p", "go"]]

    @pytest.mark.parametrize(
        "run, expected",
        [
            ("npm test", ["npm", "test"]),
            ("poetry install", ["poetry", "install"]),
            ("uv pip install x", ["uv", "pip", "install", "x"]),
            ("npm", ["npm"]),
        ],
    )
    def test_subcommand_wrappers_only_wrap_through_their_subcommand(
        self, run: str, expected: list[str]
    ) -> None:
        assert iter_commands(run) == [expected]

    def test_a_wrapper_alone_is_not_a_command(self) -> None:
        assert iter_commands("sudo") == []


class TestGhExpressions:
    def test_expression_stays_one_token(self) -> None:
        assert iter_commands("claude -p ${{ inputs.a || 'x' }} --model m") == [
            ["claude", "-p", "${{ inputs.a || 'x' }}", "--model", "m"]
        ]

    def test_expression_in_environment_is_restored(self) -> None:
        [command] = parse_commands("ANTHROPIC_MODEL=${{ vars.MODEL }} claude -p go")
        assert command.env == {"ANTHROPIC_MODEL": "${{ vars.MODEL }}"}

    def test_expression_inside_substitution_is_restored(self) -> None:
        run = 'OUT="$(claude -p ${{ inputs.prompt }})"'
        assert ["claude", "-p", "${{ inputs.prompt }}"] in iter_commands(run)


@pytest.mark.parametrize(
    "token, name",
    [
        ("claude", "claude"),
        ("/usr/local/bin/claude", "claude"),
        ("./node_modules/.bin/claude", "claude"),
        ("@anthropic-ai/claude-code", "@anthropic-ai/claude-code"),
        ("@anthropic-ai/claude-code@1.0.0", "@anthropic-ai/claude-code"),
        ("@openai/codex@latest", "@openai/codex"),
        ("codex@0.5", "codex"),
        ("@scope", "@scope"),
    ],
)
def test_command_name(token: str, name: str) -> None:
    assert command_name(token) == name
