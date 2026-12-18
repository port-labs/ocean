"""Detection cases beyond agent actions: CLIs, GitHub Agentic Workflows and
Copilot assignment.

Shapes follow the ``port-gh-app-dev/ci-agents`` mock repository.
"""

import pytest

from github.core.exporters.ci_agent_exporter.models import CiAgent
from github.core.exporters.ci_agent_exporter.shell import iter_commands
from github.core.exporters.ci_agent_exporter.workflow_agents import (
    detect_workflow_agents,
)
from github.core.exporters.file_exporter.utils import parse_content

PATH = ".github/workflows/agent.yml"


def _detect(yaml_text: str, path: str = PATH) -> list[CiAgent]:
    return detect_workflow_agents(
        path=path,
        content=parse_content(yaml_text, path),
        repo_full_name="acme/repo1",
    )


def _run_workflow(run: str, env: str = "ANTHROPIC_API_KEY") -> str:
    indented = "\n".join(f"          {line}" for line in run.splitlines())
    return f"""
name: Agent
on:
  workflow_dispatch:
    inputs:
      prompt: {{type: string}}
  repository_dispatch:
    types: [port-run]
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - env:
          {env}: ${{{{ secrets.{env} }}}}
        run: |
{indented}
"""


class TestAgentCli:
    def test_claude_print_mode(self) -> None:
        [agent] = _detect(
            _run_workflow(
                "npm install -g @anthropic-ai/claude-code\n"
                'claude -p "$TASK" \\\n'
                '  --allowedTools "Read,Edit" \\\n'
                "  --model claude-sonnet-5-5 \\\n"
                "  --output-format json > out.json"
            )
        )
        assert agent.provider == "claude-cli"
        assert agent.vendor == "anthropic"
        assert agent.mode == "headless"
        assert agent.model == "claude-sonnet-5-5"
        assert agent.prompt == "$TASK"
        assert agent.allowed_tools == ["Read", "Edit"]
        assert agent.secret_names == ["ANTHROPIC_API_KEY"]
        assert agent.dispatch_inputs == ["prompt"]
        assert agent.repository_dispatch_types == ["port-run"]

    @pytest.mark.parametrize(
        "run, provider, env",
        [
            (
                "npx -y @anthropic-ai/claude-code@latest --print 'fix'",
                "claude-cli",
                "ANTHROPIC_API_KEY",
            ),
            (
                'codex exec --full-auto "fix the failing test"',
                "codex-cli",
                "OPENAI_API_KEY",
            ),
            ('gemini -m gemini-2.5-pro -p "review"', "gemini-cli", "GEMINI_API_KEY"),
            (
                'copilot -p "triage" --allow-all-tools',
                "copilot-cli",
                "COPILOT_GITHUB_TOKEN",
            ),
            ('cursor-agent -p "do it"', "cursor-cli", "OTHER"),
            ('agent -p "$TASK" --model gpt-5', "cursor-cli", "CURSOR_API_KEY"),
            ('cd app && CI=1 claude -p "go"', "claude-cli", "ANTHROPIC_API_KEY"),
        ],
    )
    def test_cli_variants(self, run: str, provider: str, env: str) -> None:
        [agent] = _detect(_run_workflow(run, env))
        assert agent.provider == provider

    def test_codex_prompt_and_gemini_model(self) -> None:
        [codex] = _detect(_run_workflow('codex exec "fix the failing test"'))
        assert codex.prompt == "fix the failing test"
        [gemini] = _detect(_run_workflow('gemini -m gemini-2.5-pro -p "review"'))
        assert gemini.model == "gemini-2.5-pro"

    @pytest.mark.parametrize(
        "run",
        [
            "npm install -g @anthropic-ai/claude-code",
            "claude --version",
            "cat CLAUDE.md",
            'echo "run claude -p later"',
            "codex --help",
            'echo "Job name is agent. agent -p"',
            # ``agent`` without Cursor evidence is just some tool
            'agent -p "$TASK"',
            "gemini_report --prompt x",
        ],
    )
    def test_lookalike_commands_are_ignored(self, run: str) -> None:
        assert _detect(_run_workflow(run, env="SOME_TOKEN")) == []


GH_AW_LOCK = """
name: "Weekly issue activity report"
on:
  schedule:
    - cron: "0 9 * * 1"
  workflow_dispatch:
jobs:
  activation:
    runs-on: ubuntu-latest
    steps:
      - uses: github/gh-aw-actions/setup@v0
  agent:
    needs: activation
    runs-on: ubuntu-latest
    permissions:
      contents: read
      copilot-requests: write
    steps:
      - uses: actions/checkout@v4
      - env:
          COPILOT_GITHUB_TOKEN: ${{ secrets.COPILOT_GITHUB_TOKEN }}
          GH_AW_INFO_ENGINE_ID: "copilot"
        run: echo run
  safe_outputs:
    runs-on: ubuntu-latest
    steps:
      - env:
          GITHUB_TOKEN: ${{ secrets.GH_AW_TOKEN }}
        run: echo publish
"""
GH_AW_LOCK_PATH = ".github/workflows/weekly.lock.yml"


class TestGhAw:
    def test_lock_file_is_one_agent(self) -> None:
        [agent] = _detect(GH_AW_LOCK, GH_AW_LOCK_PATH)
        assert agent.identifier == f"acme/repo1/{GH_AW_LOCK_PATH}"
        assert agent.job is None
        assert agent.provider == "gh-aw"
        assert agent.engine == "copilot"
        assert agent.vendor == "github"
        assert agent.permissions == {"contents": "read", "copilot-requests": "write"}
        assert agent.triggers == ["schedule", "workflow_dispatch"]
        assert agent.secret_names == ["COPILOT_GITHUB_TOKEN", "GH_AW_TOKEN"]

    def test_lock_file_without_engine_env(self) -> None:
        lock = "on: push\njobs:\n  agent:\n    steps:\n      - uses: github/gh-aw-actions/setup@v0\n"
        [agent] = _detect(lock, GH_AW_LOCK_PATH)
        assert (agent.engine, agent.vendor) == (None, "unknown")

    def test_unparseable_lock_file_is_unconfirmed(self) -> None:
        [agent] = _detect(
            "jobs: [broken\n  - uses: github/gh-aw-actions/setup@v0",
            GH_AW_LOCK_PATH,
        )
        assert agent.provider == "gh-aw"
        assert agent.detection == "unconfirmed"


class TestCopilotAssignment:
    @pytest.mark.parametrize(
        "step",
        [
            """
      - uses: actions/github-script@v7
        with:
          github-token: ${{ secrets.COPILOT_ASSIGN_TOKEN }}
          script: |
            await github.request('POST /repos/{owner}/{repo}/issues/{issue_number}/assignees', {
              assignees: ['copilot-swe-agent[bot]'],
            });
""",
            """
      - env:
          GH_TOKEN: ${{ secrets.COPILOT_ASSIGN_TOKEN }}
        run: gh issue edit ${{ github.event.issue.number }} --add-assignee "@copilot"
""",
        ],
    )
    def test_assigning_copilot_is_a_trigger(self, step: str) -> None:
        workflow = (
            "on:\n  issues:\n    types: [labeled]\njobs:\n  assign:\n"
            "    runs-on: ubuntu-latest\n    steps:" + step
        )
        [agent] = _detect(workflow)
        assert agent.provider == "copilot-coding-agent"
        assert agent.role == "trigger"
        assert agent.mode == "assign"
        assert agent.secret_names == ["COPILOT_ASSIGN_TOKEN"]

    def test_other_assignees_are_ignored(self) -> None:
        workflow = (
            "on: issues\njobs:\n  a:\n    steps:\n"
            "      - run: gh issue edit 1 --add-assignee octocat\n"
        )
        assert _detect(workflow) == []


def test_jobs_with_different_signals_get_one_entity_each() -> None:
    workflow = """
on: workflow_dispatch
jobs:
  cli:
    runs-on: ubuntu-latest
    steps:
      - run: claude -p "x"
  action:
    runs-on: ubuntu-latest
    steps:
      - uses: openai/codex-action@v1
  tests:
    runs-on: ubuntu-latest
    steps:
      - run: npm test
"""
    agents = {agent.job: agent.provider for agent in _detect(workflow)}
    assert agents == {"cli": "claude-cli", "action": "codex-action"}


@pytest.mark.parametrize(
    "run, expected",
    [
        ("a && b; c | d", [["a"], ["b"], ["c"], ["d"]]),
        ("FOO=1 BAR=2 sudo -E node x.js", [["node", "x.js"]]),
        ('echo "a && b"', [["echo", "a && b"]]),
        ("x \\\n  --flag", [["x", "--flag"]]),
        ('echo "unbalanced', [["echo", "unbalanced"]]),
        ("npm test && poetry install", [["npm", "test"], ["poetry", "install"]]),
        ("poetry run python a.py", [["python", "a.py"]]),
    ],
)
def test_iter_commands(run: str, expected: list[list[str]]) -> None:
    assert iter_commands(run) == expected


class TestShellEdgeCases:
    def test_heredoc_body_is_data_not_commands(self) -> None:
        run = 'cat <<EOF >> "$GITHUB_STEP_SUMMARY"\nclaude -p "to reproduce"\nEOF\nnpm test'
        assert _detect(_run_workflow(run)) == []
        assert iter_commands(run)[-1] == ["npm", "test"]

    def test_quoted_heredoc_terminator_and_here_string(self) -> None:
        assert _detect(_run_workflow("python - <<-'PY'\nclaude -p x\nPY")) == []
        # ``<<<`` is a here-string, not a heredoc: the next line still runs.
        [agent] = _detect(_run_workflow('grep x <<< "$A"\nclaude -p "go"'))
        assert agent.prompt == "go"

    def test_expressions_stay_one_token(self) -> None:
        [agent] = _detect(
            _run_workflow("claude -p ${{ inputs.a || 'x' }} --model claude-opus-5-5")
        )
        assert agent.prompt == "${{ inputs.a || 'x' }}"
        assert agent.model == "claude-opus-5-5"

    def test_multi_line_quoted_prompt(self) -> None:
        [agent] = _detect(_run_workflow('claude -p "line one\nline two" --model m'))
        assert agent.prompt == "line one\nline two"
        assert agent.model == "m"

    def test_unclosed_quote_does_not_swallow_later_lines(self) -> None:
        assert iter_commands('echo "oops\nclaude -p go') == [
            ["echo", "oops"],
            ["claude", "-p", "go"],
        ]

    @pytest.mark.parametrize(
        "run",
        [
            "npx -p @anthropic-ai/claude-code claude -p go",
            "sudo -u runner claude -p go",
            "npm exec -- claude -p go",
            "env -i HOME=/tmp claude -p go",
        ],
    )
    def test_wrappers_with_flags(self, run: str) -> None:
        [agent] = _detect(_run_workflow(run))
        assert agent.provider == "claude-cli"


class TestSignalPrecision:
    def test_checking_copilot_as_author_is_not_an_assignment(self) -> None:
        workflow = """
on: pull_request
jobs:
  approve:
    steps:
      - uses: actions/github-script@v7
        with:
          script: |
            const pr = context.payload.pull_request;
            if (pr.user.login === 'copilot-swe-agent[bot]') {
              await github.rest.pulls.createReview({event: 'APPROVE'});
            }
            if (pr.assignees.some(a => a.login === 'copilot-swe-agent[bot]')) {}
"""
        assert _detect(workflow) == []

    def test_add_assignees_call_is_an_assignment(self) -> None:
        workflow = """
on: issues
jobs:
  assign:
    steps:
      - uses: actions/github-script@v7
        with:
          script: |
            await github.rest.issues.addAssignees({
              owner, repo, issue_number,
              assignees: ["copilot-swe-agent[bot]"],
            });
"""
        [agent] = _detect(workflow)
        assert agent.role == "trigger"

    def test_model_from_anthropic_model_env(self) -> None:
        workflow = _run_workflow('claude -p "go"').replace(
            "    runs-on: ubuntu-latest\n",
            "    runs-on: ubuntu-latest\n    env:\n      ANTHROPIC_MODEL: claude-opus-5-5\n",
        )
        [agent] = _detect(workflow)
        assert agent.model == "claude-opus-5-5"
        # A --model flag wins over the environment.
        [flagged] = _detect(workflow.replace('-p "go"', '-p "go" --model m'))
        assert flagged.model == "m"


GRAPHQL_ASSIGN = """
on: workflow_dispatch
jobs:
  assign:
    runs-on: ubuntu-latest
    steps:
      - id: bot
        run: |
          gh api graphql -f query='{ repository(owner: "o", name: "r") {
            suggestedActors(capabilities: [CAN_BE_ASSIGNED], first: 100) { nodes { login } } } }' \\
            | jq -r '.data.repository.suggestedActors.nodes[] | select(.login == "copilot-swe-agent") | .id'
        env:
          GH_TOKEN: ${{ secrets.LOOKUP_TOKEN }}
      - run: |
          gh api graphql -f query="mutation { replaceActorsForAssignable(input: {
            assignableId: \\"$ISSUE\\", actorIds: [\\"${{ steps.bot.outputs.id }}\\"] }) { clientMutationId } }"
        env:
          GH_TOKEN: ${{ secrets.ASSIGN_TOKEN }}
"""


class TestCopilotGraphqlAssignment:
    def test_lookup_and_mutation_in_one_job(self) -> None:
        [agent] = _detect(GRAPHQL_ASSIGN)
        assert agent.provider == "copilot-coding-agent"
        assert agent.role == "trigger"
        # Attributed to the step that assigns, not the lookup.
        assert agent.secret_names == ["ASSIGN_TOKEN"]

    def test_mutation_without_copilot_is_ignored(self) -> None:
        assert _detect(GRAPHQL_ASSIGN.replace("copilot-swe-agent", "octocat")) == []


class TestShellCommandForms:
    @pytest.mark.parametrize(
        "run",
        [
            'OUT="$(claude -p \'fix it\' --model m)"\necho "$OUT"',
            'echo "$(claude -p \'fix it\' --model m)" >> "$GITHUB_STEP_SUMMARY"',
            "if ! claude -p 'fix it' --model m; then exit 1; fi",
            "for f in a; do claude -p 'fix it' --model m; done",
            "timeout 30m claude -p 'fix it' --model m",
            "timeout -k 10s 30m claude -p 'fix it' --model m",
            "time -p claude -p 'fix it' --model m",
            "nohup claude -p 'fix it' --model m &",
        ],
    )
    def test_claude_found_in_shell_constructs(self, run: str) -> None:
        [agent] = _detect(_run_workflow(run))
        assert (agent.provider, agent.prompt, agent.model) == (
            "claude-cli",
            "fix it",
            "m",
        )

    @pytest.mark.parametrize(
        ("run", "env", "provider"),
        [
            ('gemini --prompt="review this"', "GEMINI_API_KEY", "gemini-cli"),
            (
                "copilot --prompt=review\\ this --allow-all-tools",
                "COPILOT_GITHUB_TOKEN",
                "copilot-cli",
            ),
        ],
    )
    def test_prompt_flag_with_equals(self, run: str, env: str, provider: str) -> None:
        [agent] = _detect(_run_workflow(run, env=env))
        assert (agent.provider, agent.prompt) == (provider, "review this")

    @pytest.mark.parametrize(
        "run",
        [
            # ``<<`` inside quotes is not a heredoc and must not hide later lines.
            'python -c "print(1 << n)"\nclaude -p go',
            # A heredoc that never ends is not trusted to hide the rest.
            "cat <<EOF > f\nhello\nclaude -p go",
        ],
    )
    def test_misread_heredoc_does_not_hide_commands(self, run: str) -> None:
        [agent] = _detect(_run_workflow(run))
        assert agent.prompt == "go"

    @pytest.mark.parametrize(
        "run",
        [
            "echo '$(claude -p fix)'",
            "gh pr comment 1 --body 'Output: \"$(claude -p fix)\"'",
        ],
    )
    def test_single_quoted_substitution_is_text(self, run: str) -> None:
        assert _detect(_run_workflow(run)) == []

    def test_nested_substitution(self) -> None:
        [agent] = _detect(_run_workflow('echo "$(echo "$(claude -p go)")"'))
        assert agent.prompt == "go"

    def test_backticks_in_single_quoted_markdown_are_not_commands(self) -> None:
        run = "gh pr comment 1 --body 'Run `claude -p fix` locally'"
        assert _detect(_run_workflow(run)) == []


class TestCliArguments:
    @pytest.mark.parametrize(
        ("run", "prompt", "model"),
        [
            ("codex -m gpt-5 exec 'fix it'", "fix it", "gpt-5"),
            ("codex exec --model gpt-5 'fix it'", "fix it", "gpt-5"),
            (
                "codex --sandbox read-only exec -m gpt-5 --json 'fix it'",
                "fix it",
                "gpt-5",
            ),
        ],
    )
    def test_codex_options_around_exec(self, run: str, prompt: str, model: str) -> None:
        [agent] = _detect(_run_workflow(run, env="OPENAI_API_KEY"))
        assert (agent.provider, agent.prompt, agent.model) == (
            "codex-cli",
            prompt,
            model,
        )

    @pytest.mark.parametrize(
        "run",
        [
            "claude -p --model m 'fix it'",
            "claude 'fix it' -p --model m",
            "claude --allowedTools Read Edit --model m -p 'fix it'",
        ],
    )
    def test_claude_prompt_anywhere(self, run: str) -> None:
        [agent] = _detect(_run_workflow(run))
        assert (agent.prompt, agent.model) == ("fix it", "m")

    def test_cursor_prompt_after_other_flags(self) -> None:
        [agent] = _detect(
            _run_workflow(
                "cursor-agent -p --model gpt-5 'fix it'", env="CURSOR_API_KEY"
            )
        )
        assert (agent.prompt, agent.model) == ("fix it", "gpt-5")

    def test_inline_anthropic_model_wins_over_env(self) -> None:
        workflow = _run_workflow("ANTHROPIC_MODEL=inline claude -p go").replace(
            "    runs-on: ubuntu-latest\n",
            "    runs-on: ubuntu-latest\n    env:\n      ANTHROPIC_MODEL: from-env\n",
        )
        [agent] = _detect(workflow)
        assert agent.model == "inline"

    def test_line_continuation_joins_without_space(self) -> None:
        assert iter_commands("cla\\\nude -p go") == [["claude", "-p", "go"]]
        assert iter_commands("claude -p go \\\n  --model m") == [
            ["claude", "-p", "go", "--model", "m"]
        ]

    def test_unquoted_heredoc_runs_its_substitutions(self) -> None:
        run = "cat <<EOF > out.md\nResult: $(claude -p go)\nEOF"
        [agent] = _detect(_run_workflow(run))
        assert agent.prompt == "go"

    def test_quoted_heredoc_substitutions_are_text(self) -> None:
        run = "cat <<'EOF' > out.md\nRun $(claude -p go) yourself\nEOF"
        assert _detect(_run_workflow(run)) == []


def _assign_workflow(run: str) -> str:
    indented = "\n".join(f"          {line}" for line in run.splitlines())
    return f"""
on: issues
jobs:
  assign:
    runs-on: ubuntu-latest
    steps:
      - run: |
{indented}
"""


class TestCopilotAssigneeForms:
    @pytest.mark.parametrize(
        "run",
        [
            "gh issue edit 1 --add-assignee \\\n  @copilot",
            "gh issue edit 1 --add-assignee\t@copilot",
            "gh issue edit 1 --add-assignee octocat,@copilot",
            "gh issue edit 1 --add-assignee @Copilot",
            "gh issue edit 1 --add-assignee=Copilot-SWE-Agent",
            "gh issue create --title t --assignee @copilot",
        ],
    )
    def test_assignment_forms(self, run: str) -> None:
        [agent] = _detect(_assign_workflow(run))
        assert agent.role == "trigger"

    @pytest.mark.parametrize(
        "run",
        [
            'echo "gh issue edit 1 --add-assignee @copilot"',
            "cat <<EOF\nRun: gh issue edit 1 --add-assignee @copilot\nEOF",
            "gh issue edit 1 --add-assignee octocat",
        ],
    )
    def test_text_that_does_not_assign(self, run: str) -> None:
        assert _detect(_assign_workflow(run)) == []

    def test_graphql_mutation_unrelated_to_copilot(self) -> None:
        workflow = """
on: pull_request
jobs:
  reviewers:
    runs-on: ubuntu-latest
    steps:
      - id: check
        run: |
          if [ "$AUTHOR" = "copilot-swe-agent" ]; then echo bot; fi
      - id: reassign
        run: |
          gh api graphql -f query='mutation { replaceActorsForAssignable(input: {assignableId: "${{ steps.lookup.outputs.id }}", actorIds: ["U1"]}) { clientMutationId } }'
"""
        assert _detect(workflow) == []
