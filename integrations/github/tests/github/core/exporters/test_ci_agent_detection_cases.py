"""Detection cases beyond agent actions: CLIs, SDK scripts, local actions,
GitHub Agentic Workflows and Copilot assignment.

Shapes follow the ``port-gh-app-dev/ci-agents`` mock repository.
"""

from typing import Any

import pytest

from github.core.exporters.ci_agent_exporter.gh_aw import gh_aw_details
from github.core.exporters.ci_agent_exporter.models import CiAgent
from github.core.exporters.ci_agent_exporter.paths import (
    is_copilot_profile_path,
    is_workflow_path,
)
from github.core.exporters.ci_agent_exporter.agent_sdks import (
    detect_agent_sdk,
    script_model,
)
from github.core.exporters.ci_agent_exporter.step_scripts import script_argument
from github.core.exporters.ci_agent_exporter.workflow_agents import (
    detect_workflow_agents,
    related_file_requests,
)
from github.core.exporters.file_exporter.utils import parse_content

PATH = ".github/workflows/agent.yml"


def _detect(
    yaml_text: str, related: dict[str, str] | None = None, path: str = PATH
) -> list[CiAgent]:
    return detect_workflow_agents(
        path=path,
        content=parse_content(yaml_text, path),
        repo_full_name="acme/repo1",
        related_files=related,
    )


def _requests(yaml_text: str, path: str = PATH) -> list[tuple[str, ...]]:
    return related_file_requests(path=path, content=parse_content(yaml_text, path))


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


class TestSdkScript:
    CLAUDE_SDK = 'import { query } from "@anthropic-ai/claude-agent-sdk";\n'
    WORKFLOW = _run_workflow("npm install\nnode scripts/claude-agent.mjs")

    def test_script_importing_sdk_is_an_agent(self) -> None:
        assert _requests(self.WORKFLOW) == [("scripts/claude-agent.mjs",)]
        [agent] = _detect(
            self.WORKFLOW,
            {
                "scripts/claude-agent.mjs": self.CLAUDE_SDK
                + 'query({options: {model: "claude-opus-5-5"}})'
            },
        )
        assert agent.provider == "claude-agent-sdk"
        assert agent.mode == "script"
        assert agent.entrypoint == "scripts/claude-agent.mjs"
        assert agent.model == "claude-opus-5-5"
        assert agent.secret_names == ["ANTHROPIC_API_KEY"]

    @pytest.mark.parametrize(
        "script, content, provider",
        [
            (
                "scripts/vercel-agent.mjs",
                'import { ToolLoopAgent } from "ai";\nnew ToolLoopAgent({model: "openai/gpt-4.1"})',
                "vercel-ai-sdk",
            ),
            (
                "scripts/agent.py",
                'from pydantic_ai import Agent\nAgent("openai:gpt-4o")',
                "pydantic-ai",
            ),
            (
                "scripts/agent.py",
                "from claude_agent_sdk import query\n",
                "claude-agent-sdk",
            ),
        ],
    )
    def test_supported_sdks(self, script: str, content: str, provider: str) -> None:
        runner = "python" if script.endswith(".py") else "node"
        [agent] = _detect(
            _run_workflow(f"{runner} {script}", "OPENAI_API_KEY"), {script: content}
        )
        assert agent.provider == provider

    @pytest.mark.parametrize(
        "content",
        [
            # one-shot model call, not an agent loop
            'import { generateText } from "ai";',
            "import anthropic\nanthropic.Anthropic().messages.create()",
            "console.log('build')",
        ],
    )
    def test_script_without_agent_sdk_is_ignored(self, content: str) -> None:
        assert _detect(self.WORKFLOW, {"scripts/claude-agent.mjs": content}) == []

    def test_missing_script_is_ignored(self) -> None:
        assert _detect(self.WORKFLOW, {}) == []

    def test_job_without_model_credentials_requests_nothing(self) -> None:
        assert _requests(_run_workflow("node scripts/build.js", "NPM_TOKEN")) == []

    def test_cloud_login_counts_as_model_credentials(self) -> None:
        workflow = """
on: push
jobs:
  a:
    runs-on: ubuntu-latest
    steps:
      - uses: aws-actions/configure-aws-credentials@v4
      - run: python agent.py
"""
        assert _requests(workflow) == [("agent.py",)]

    @pytest.mark.parametrize(
        "run, expected",
        [
            ("python -m pytest", []),
            ('python -c "print(1)"', []),
            ("node $SCRIPT", []),
            ("uv run python tools/agent.py --fast", [("app/tools/agent.py",)]),
            ("npx tsx ./src/agent.ts", [("app/src/agent.ts",)]),
            ("node ../outside.js", [("outside.js",)]),
            ("node ../../escape.js", []),
        ],
    )
    def test_script_paths_follow_working_directory(
        self, run: str, expected: list[tuple[str, ...]]
    ) -> None:
        workflow = f"""
on: push
jobs:
  a:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: app
    env:
      OPENAI_API_KEY: ${{{{ secrets.OPENAI_API_KEY }}}}
    steps:
      - run: {run}
"""
        assert _requests(workflow) == expected

    def test_jobs_with_action_or_cli_request_nothing(self) -> None:
        workflow = _run_workflow('claude -p "x"\nnode scripts/a.mjs')
        assert _requests(workflow) == []


class TestLocalCompositeAction:
    WORKFLOW = """
on: issue_comment
jobs:
  agent:
    runs-on: ubuntu-latest
    steps:
      - uses: ./.github/actions/run-agent
        with:
          api-key: ${{ secrets.ANTHROPIC_API_KEY }}
          task: "/fix-tests"
"""
    ACTION = """
name: run-agent
inputs:
  api-key: {required: true}
  task: {default: "/review"}
  model: {default: claude-opus-5-5}
runs:
  using: composite
  steps:
    - uses: anthropics/claude-code-action@v1
      with:
        anthropic_api_key: ${{ inputs.api-key }}
        prompt: ${{ inputs.task }}
        claude_args: --model claude-sonnet-5-5
"""

    def test_composite_wrapping_agent_action(self) -> None:
        assert _requests(self.WORKFLOW) == [
            (
                ".github/actions/run-agent/action.yml",
                ".github/actions/run-agent/action.yaml",
            )
        ]
        [agent] = _detect(
            self.WORKFLOW, {".github/actions/run-agent/action.yaml": self.ACTION}
        )
        assert agent.provider == "claude-code-action"
        assert agent.action == "anthropics/claude-code-action"
        assert agent.source_path == ".github/actions/run-agent/action.yaml"
        assert agent.mode == "automation"
        assert agent.prompt == "/fix-tests"
        assert agent.declared_skills == ["fix-tests"]
        assert agent.model == "claude-sonnet-5-5"
        assert agent.secret_names == ["ANTHROPIC_API_KEY"]

    def test_composite_running_cli(self) -> None:
        action = 'runs:\n  using: composite\n  steps:\n    - run: claude -p "go"\n      shell: bash\n'
        [agent] = _detect(
            self.WORKFLOW, {".github/actions/run-agent/action.yml": action}
        )
        assert agent.provider == "claude-cli"
        assert agent.action == "./.github/actions/run-agent"

    @pytest.mark.parametrize(
        "action",
        ["runs:\n  using: composite\n  steps:\n    - run: npm ci\n", "{{{ broken", ""],
    )
    def test_composite_without_agent_is_ignored(self, action: str) -> None:
        assert (
            _detect(self.WORKFLOW, {".github/actions/run-agent/action.yml": action})
            == []
        )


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
GH_AW_SOURCE_PATH = ".github/workflows/weekly.md"


class TestGhAw:
    def test_markdown_source_alone_is_not_an_agent(self) -> None:
        # Only the compiled lock file runs, so detection starts from it; the
        # ``.md`` is never read on its own, only to enrich its lock file.
        assert not is_workflow_path(GH_AW_SOURCE_PATH)
        assert not is_copilot_profile_path(GH_AW_SOURCE_PATH)

    def test_lock_file_with_source(self) -> None:
        source = """---
on: weekly
engine:
  id: claude
  model: claude-sonnet-5-5
tools:
  github:
    toolsets: [issues]
mcp-servers:
  notion: {url: https://mcp.notion.com}
safe-outputs:
  create-issue:
  add-comment:
---
# Weekly report
Summarise /triage results.
"""
        assert _requests(GH_AW_LOCK, GH_AW_LOCK_PATH) == [(GH_AW_SOURCE_PATH,)]
        [agent] = _detect(GH_AW_LOCK, {GH_AW_SOURCE_PATH: source}, GH_AW_LOCK_PATH)
        assert agent.identifier == f"acme/repo1/{GH_AW_LOCK_PATH}"
        assert agent.job_display_name == "agent"
        assert agent.job is None
        assert agent.provider == "gh-aw"
        # the compiled lock file wins over the source for the engine
        assert agent.engine == "copilot"
        assert agent.vendor == "github"
        assert agent.model == "claude-sonnet-5-5"
        assert agent.source_path == GH_AW_SOURCE_PATH
        assert agent.prompt and agent.prompt.startswith("# Weekly report")
        assert agent.allowed_tools == ["github"]
        assert agent.declared_mcp_servers == ["notion"]
        assert agent.safe_outputs == ["create-issue", "add-comment"]
        assert agent.permissions == {"contents": "read", "copilot-requests": "write"}
        assert agent.triggers == ["schedule", "workflow_dispatch"]
        assert agent.secret_names == ["COPILOT_GITHUB_TOKEN", "GH_AW_TOKEN"]

    def test_lock_file_without_source(self) -> None:
        [agent] = _detect(GH_AW_LOCK, {}, GH_AW_LOCK_PATH)
        assert agent.engine == "copilot"
        assert agent.source_path is None
        assert agent.prompt is None

    def test_engine_from_source_when_lock_has_none(self) -> None:
        lock = "on: push\njobs:\n  agent:\n    steps:\n      - uses: github/gh-aw-actions/setup@v0\n"
        [agent] = _detect(
            lock,
            {GH_AW_SOURCE_PATH: "---\non: push\nengine: codex\n---\nGo"},
            GH_AW_LOCK_PATH,
        )
        assert agent.engine == "codex"
        assert agent.vendor == "openai"

    def test_broken_source_keeps_lock_data(self) -> None:
        [agent] = _detect(
            GH_AW_LOCK,
            {GH_AW_SOURCE_PATH: "---\non: [broken\n---\nbody"},
            GH_AW_LOCK_PATH,
        )
        assert agent.engine == "copilot"
        assert agent.source_path is None

    def test_unparseable_lock_file_is_unconfirmed(self) -> None:
        [agent] = _detect(
            "jobs: [broken\n  - uses: github/gh-aw-actions/setup@v0",
            {},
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
    "command, expected",
    [
        (["node", "--require", "dotenv/config", "a.mjs"], "a.mjs"),
        (["bun", "run", "a.ts"], "a.ts"),
        (["deno", "run", "-A", "a.ts"], "a.ts"),
        (["./scripts/agent.py"], "./scripts/agent.py"),
        (["node", "-e", "x.js"], None),
        (["make", "a.py"], None),
    ],
)
def test_script_argument(command: list[str], expected: Any) -> None:
    assert script_argument(command) == expected


class TestShellEdgeCases:
    def test_heredoc_body_is_data_not_commands(self) -> None:
        run = 'cat <<EOF >> "$GITHUB_STEP_SUMMARY"\nclaude -p "to reproduce"\nEOF\nnpm test'
        assert _detect(_run_workflow(run)) == []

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

    @pytest.mark.parametrize(
        "run",
        [
            "node $GITHUB_WORKSPACE/scripts/a.mjs",
            "node ${GITHUB_WORKSPACE}/scripts/a.mjs",
            "node ${{ github.workspace }}/scripts/a.mjs",
        ],
    )
    def test_workspace_prefixed_scripts(self, run: str) -> None:
        assert _requests(_run_workflow(run)) == [("scripts/a.mjs",)]

    def test_other_expression_paths_are_not_fetched(self) -> None:
        assert _requests(_run_workflow("node ${{ inputs.dir }}/a.mjs")) == []


class TestSignalPrecision:
    @pytest.mark.parametrize(
        "content",
        [
            'const deps = ["@anthropic-ai/claude-agent-sdk", "ai"];',
            "// we used to import @anthropic-ai/claude-agent-sdk here",
        ],
    )
    def test_sdk_name_without_import_is_not_an_agent(self, content: str) -> None:
        workflow = _run_workflow("node scripts/claude-agent.mjs")
        assert _detect(workflow, {"scripts/claude-agent.mjs": content}) == []

    @pytest.mark.parametrize(
        "content",
        [
            'const { query } = require("@anthropic-ai/claude-agent-sdk");',
            'const sdk = await import("@anthropic-ai/claude-agent-sdk");',
            "import { tool } from '@anthropic-ai/claude-agent-sdk/tools';",
        ],
    )
    def test_sdk_import_forms(self, content: str) -> None:
        workflow = _run_workflow("node scripts/claude-agent.mjs")
        [agent] = _detect(workflow, {"scripts/claude-agent.mjs": content})
        assert agent.provider == "claude-agent-sdk"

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

    @pytest.mark.parametrize(
        ("run", "expected"),
        [
            ("cd agent && node run.mjs", [("agent/run.mjs",)]),
            ("cd agent\nnode ./run.mjs", [("agent/run.mjs",)]),
            ("cd $GITHUB_WORKSPACE/tools && node run.mjs", [("tools/run.mjs",)]),
            ('cd "$DIR" && node run.mjs', []),
            ("python3.12 scripts/agent.py", [("scripts/agent.py",)]),
            ("OUT=$(node scripts/agent.mjs)", [("scripts/agent.mjs",)]),
        ],
    )
    def test_script_paths(self, run: str, expected: list[tuple[str, ...]]) -> None:
        assert _requests(_run_workflow(run)) == expected


class TestModelsAndOutputs:
    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            (
                'new ToolLoopAgent({ model: anthropic("claude-sonnet-4-5") })',
                "anthropic/claude-sonnet-4-5",
            ),
            ('options = {"model": "claude-opus-4"}', "claude-opus-4"),
            ('Agent(model=OpenAIModel("gpt-4o"))', None),
        ],
    )
    def test_script_model(self, content: str, expected: str | None) -> None:
        assert script_model(content) == expected

    def test_safe_output_settings_are_not_outputs(self) -> None:
        source = (
            "---\nengine: claude\nsafe-outputs:\n  create-issue:\n  staged: true\n"
            "  github-token: ${{ secrets.T }}\n  threat-detection: false\n"
            "  jobs:\n    notify-slack: {}\n---\nDo it\n"
        )
        details = gh_aw_details(workflow={}, source_path="x.md", source=source)
        assert details.safe_outputs == ["create-issue", "notify-slack"]


class TestRelatedFileRequests:
    def test_steps_after_the_first_signal_are_not_read(self) -> None:
        workflow = """
on: push
jobs:
  agent:
    runs-on: ubuntu-latest
    env:
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
    steps:
      - uses: ./.github/actions/agent
      - run: node scripts/agent.mjs
      - run: claude -p "summarise"
      - run: node scripts/after.mjs
"""
        assert _requests(workflow) == [
            (".github/actions/agent/action.yml", ".github/actions/agent/action.yaml"),
            ("scripts/agent.mjs",),
        ]

    def test_earlier_composite_action_wins_over_later_cli(self) -> None:
        workflow = """
on: push
jobs:
  agent:
    runs-on: ubuntu-latest
    steps:
      - uses: ./.github/actions/agent
        with:
          token: ${{ secrets.BOT_TOKEN }}
      - run: claude -p "summarise"
"""
        action = (
            "runs:\n  using: composite\n  steps:\n    - uses: openai/codex-action@v1\n"
        )
        [agent] = _detect(workflow, {".github/actions/agent/action.yml": action})
        assert agent.provider == "codex-action"
        assert agent.secret_names == ["BOT_TOKEN"]

    def test_local_action_is_read_without_a_model_credential(self) -> None:
        workflow = """
on: push
jobs:
  agent:
    runs-on: ubuntu-latest
    steps:
      - uses: ./.github/actions/agent
      - run: node scripts/build.mjs
"""
        assert _requests(workflow) == [
            (".github/actions/agent/action.yml", ".github/actions/agent/action.yaml")
        ]

    @pytest.mark.parametrize(
        "working_directory",
        [
            "${{ github.workspace }}/app",
            "$GITHUB_WORKSPACE/app",
            "${GITHUB_WORKSPACE}/app",
        ],
    )
    def test_workspace_working_directory(self, working_directory: str) -> None:
        workflow = _run_workflow("node agent.mjs").replace(
            "        run: |",
            f"        working-directory: {working_directory}\n        run: |",
        )
        assert _requests(workflow) == [("app/agent.mjs",)]


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (["node", "--require", "./setup.js", "app.js"], "app.js"),
        (["node", "--import", "./register.mjs", "app.mjs"], "app.mjs"),
        (["node", "-r", "dotenv/config.js", "agent.mjs"], "agent.mjs"),
        (["bun", "--preload", "./p.ts", "run", "agent.ts"], "agent.ts"),
        (["deno", "run", "-c", "deno.ts", "agent.ts"], "agent.ts"),
    ],
)
def test_runner_flag_values_are_not_the_script(
    command: list[str], expected: str
) -> None:
    assert script_argument(command) == expected


@pytest.mark.parametrize(
    ("content", "provider"),
    [
        ("from pydantic_ai import Agent", "pydantic-ai"),
        ("from pydantic_ai import (\n    RunContext,\n    Agent,\n)", "pydantic-ai"),
        (
            "import pydantic_ai\nagent = pydantic_ai.Agent('openai:gpt-4o')",
            "pydantic-ai",
        ),
        ("from pydantic_ai.models.openai import OpenAIModel", None),
        ("from pydantic_ai import AgentRunResult", None),
    ],
)
def test_pydantic_ai_needs_the_agent_class(content: str, provider: str | None) -> None:
    signature = detect_agent_sdk(content)
    assert (signature.provider if signature else None) == provider


class TestScriptLocations:
    @pytest.mark.parametrize(
        ("run", "expected"),
        [
            # A path from the checkout root ignores the working directory.
            ("cd tools && node $GITHUB_WORKSPACE/scripts/a.mjs", [("scripts/a.mjs",)]),
            (
                "cd tools && node ${{ github.workspace }}/scripts/a.mjs",
                [("scripts/a.mjs",)],
            ),
            ("uv run --directory scripts python agent.py", [("scripts/agent.py",)]),
            ("uv run --directory=scripts python agent.py", [("scripts/agent.py",)]),
            ("env -C tools node agent.mjs", [("tools/agent.mjs",)]),
            # A ``cd`` in a subshell ends with it.
            (
                "(cd scripts && node a.mjs)\nnode b.mjs",
                [("scripts/a.mjs",), ("b.mjs",)],
            ),
            (
                'OUT="$(cd scripts && node a.mjs)"\nnode b.mjs',
                [("scripts/a.mjs",), ("b.mjs",)],
            ),
        ],
    )
    def test_script_paths(self, run: str, expected: list[tuple[str, ...]]) -> None:
        assert _requests(_run_workflow(run)) == expected

    def test_working_directory_and_rooted_script(self) -> None:
        workflow = _run_workflow("node $GITHUB_WORKSPACE/scripts/a.mjs").replace(
            "        run: |", "        working-directory: app\n        run: |"
        )
        assert _requests(workflow) == [("scripts/a.mjs",)]

    def test_google_api_key_counts_as_a_model_credential(self) -> None:
        workflow = _run_workflow("python agent.py", env="GOOGLE_API_KEY")
        assert _requests(workflow) == [("agent.py",)]


@pytest.mark.parametrize(
    "content",
    [
        '// import { query } from "@anthropic-ai/claude-agent-sdk";',
        '/* import { ToolLoopAgent } from "ai"; */',
        "# from claude_agent_sdk import query",
        "from pydantic_ai import RunContext  # Agent",
    ],
)
def test_commented_sdk_imports_are_not_agents(content: str) -> None:
    assert detect_agent_sdk(content) is None


class TestReusableWorkflows:
    CALLER = """
on: issues
jobs:
  triage:
    uses: ./.github/workflows/agent.yml
    secrets: inherit
"""
    CALLEE = """
on:
  workflow_call:
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
          prompt: triage
"""

    def test_caller_is_not_an_agent_and_fetches_nothing(self) -> None:
        caller_path = ".github/workflows/on-issue.yml"
        assert _detect(self.CALLER, path=caller_path) == []
        assert _requests(self.CALLER, caller_path) == []

    def test_callee_is_detected_from_its_own_file(self) -> None:
        [agent] = _detect(self.CALLEE, path=".github/workflows/agent.yml")
        assert agent.identifier == "acme/repo1/.github/workflows/agent.yml"
        assert agent.provider == "claude-code-action"
        assert agent.triggers == ["workflow_call"]
        assert agent.secret_names == ["ANTHROPIC_API_KEY"]
