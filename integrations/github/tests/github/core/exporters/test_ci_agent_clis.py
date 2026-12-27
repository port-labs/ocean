"""Unit tests for recognizing agent CLIs and reading their arguments
(``agent_clis.py``)."""

import shlex

import pytest

from github.core.exporters.ci_agent_exporter.agent_clis import (
    AgentCliSignature,
    cli_prompt,
    flag_value,
    match_agent_cli,
)


def _match(command: str, job_text: str = "") -> AgentCliSignature | None:
    return match_agent_cli(shlex.split(command), job_text)


class TestMatchAgentCli:
    @pytest.mark.parametrize(
        "command, provider",
        [
            ("claude -p go", "claude-cli"),
            ("claude --print go", "claude-cli"),
            ("@anthropic-ai/claude-code -p go", "claude-cli"),
            ("codex exec go", "codex-cli"),
            ("codex e go", "codex-cli"),
            ("codex -m gpt-5 exec go", "codex-cli"),
            ("gemini -p go", "gemini-cli"),
            ("gemini --prompt=go", "gemini-cli"),
            ("copilot -p go", "copilot-cli"),
            ("cursor-agent -p go", "cursor-cli"),
        ],
    )
    def test_headless_runs(self, command: str, provider: str) -> None:
        signature = _match(command)
        assert signature is not None
        assert signature.provider == provider

    @pytest.mark.parametrize(
        "command",
        [
            "claude --version",
            "claude",
            "codex login",
            "codex -m exec",
            "gemini --version",
            "npm install -g @anthropic-ai/claude-code",
            "node claude -p go",
        ],
    )
    def test_not_headless_runs(self, command: str) -> None:
        assert _match(command) is None

    def test_generic_cursor_command_needs_cursor_evidence(self) -> None:
        assert _match("agent -p go") is None
        signature = _match("agent -p go", job_text='{"CURSOR_API_KEY": "x"}')
        assert signature is not None
        assert signature.provider == "cursor-cli"


class TestCliPrompt:
    @pytest.mark.parametrize(
        "command, prompt",
        [
            ("claude -p 'fix it'", "fix it"),
            ("claude -p --model m 'fix it'", "fix it"),
            ("claude 'fix it' -p", "fix it"),
            ("claude --allowedTools Read Edit -p 'fix it'", "fix it"),
            ("claude -p --output-format=json 'fix it'", "fix it"),
            ("claude -p -- 'fix it'", "fix it"),
            ("codex exec 'fix it'", "fix it"),
            ("codex --sandbox read-only exec -m gpt-5 --json 'fix it'", "fix it"),
            ("gemini -m pro -p 'fix it'", "fix it"),
            ("copilot --prompt='fix it' --allow-all-tools", "fix it"),
            ("cursor-agent -p --model gpt-5 'fix it'", "fix it"),
        ],
    )
    def test_prompt(self, command: str, prompt: str) -> None:
        tokens = shlex.split(command)
        signature = match_agent_cli(tokens, "")
        assert signature is not None
        assert cli_prompt(signature, tokens) == prompt

    @pytest.mark.parametrize(
        "command", ["claude -p", "codex exec", "claude -p --model m"]
    )
    def test_no_prompt(self, command: str) -> None:
        tokens = shlex.split(command)
        signature = match_agent_cli(tokens, "")
        assert signature is not None
        assert cli_prompt(signature, tokens) is None


@pytest.mark.parametrize(
    "args, value",
    [
        (["--model", "m"], "m"),
        (["--model=m"], "m"),
        (["-m", "m"], "m"),
        (["--model="], None),
        (["--model", "--json"], None),
        (["--model"], None),
        (["--other", "x"], None),
    ],
)
def test_flag_value(args: list[str], value: str | None) -> None:
    assert flag_value(args, "--model", "-m") == value
