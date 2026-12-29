from typing import Any

import pytest

from github.core.exporters.ci_agent_exporter.copilot_profile import (
    detect_copilot_profile,
    parse_copilot_setup_steps,
)
from github.core.exporters.ci_agent_exporter.models import (
    CiAgent,
    CiAgentRawItem,
    CopilotSetupSteps,
)
from github.core.exporters.ci_agent_exporter.parsing import parse_claude_args
from github.core.exporters.ci_agent_exporter.paths import (
    is_copilot_profile_path,
    is_workflow_path,
)
from github.core.exporters.ci_agent_exporter.workflow_agents import (
    detect_workflow_agents,
)
from github.core.exporters.file_exporter.utils import parse_content

REPOSITORY = {"name": "repo1", "full_name": "acme/repo1"}
WORKFLOW_PATH = ".github/workflows/claude.yml"


def _detect(yaml_text: str, path: str = WORKFLOW_PATH) -> list[CiAgent]:
    return detect_workflow_agents(
        path=path,
        content=parse_content(yaml_text, path),
        repo_full_name="test-org/repo1",
        blob_sha="sha1",
    )


INTERACTIVE = """
name: Claude Code
on:
  issue_comment:
    types: [created]
permissions:
  contents: read
jobs:
  claude:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v4
      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
"""

AUTOMATION = """
name: Triage
on:
  schedule:
    - cron: "0 6 * * 1"
  workflow_dispatch:
jobs:
  triage:
    runs-on: [self-hosted, linux]
    permissions:
      issues: write
    env:
      ANTHROPIC_BASE_URL: https://gateway.internal
    steps:
      - uses: anthropics/claude-code-action@v1
        with:
          prompt: "/triage-stale-issues and then /label-bugs"
          claude_args: >-
            --model claude-sonnet-5-5
            --allowedTools "Bash(gh issue:*),Read"
            --mcp-config .github/mcp.json
          plugins: "my-plugin@my-marketplace"
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
          use_bedrock: "true"
"""


class TestDetectWorkflowAgents:
    def test_interactive_claude_code_action(self) -> None:
        agents = _detect(INTERACTIVE)

        assert len(agents) == 1
        agent = agents[0]
        assert agent.identifier == "test-org/repo1/.github/workflows/claude.yml"
        assert agent.job is None
        assert agent.name == "Claude Code"
        assert agent.provider == "claude-code-action"
        assert agent.vendor == "anthropic"
        assert agent.role == "agent"
        assert agent.detection == "confirmed"
        assert agent.mode == "interactive"
        assert agent.action == "anthropics/claude-code-action"
        assert agent.version == "v1"
        assert agent.triggers == ["issue_comment"]
        assert agent.runs_on == "ubuntu-latest"
        assert agent.permissions == {"contents": "read"}
        assert agent.timeout_minutes == 20
        assert agent.secret_names == ["ANTHROPIC_API_KEY"]
        assert agent.prompt is None
        assert agent.blob_sha == "sha1"

    def test_automation_mode_extracts_config(self) -> None:
        (agent,) = _detect(AUTOMATION)

        assert agent.mode == "automation"
        assert agent.triggers == ["schedule", "workflow_dispatch"]
        assert agent.runs_on == ["self-hosted", "linux"]
        assert agent.permissions == {"issues": "write"}
        assert agent.model == "claude-sonnet-5-5"
        assert agent.allowed_tools == ["Bash(gh issue:*)", "Read"]
        assert agent.mcp_config == [".github/mcp.json"]
        assert agent.declared_skills == ["label-bugs", "triage-stale-issues"]
        assert agent.declared_plugins == ["my-plugin@my-marketplace"]
        assert agent.base_url_env_keys == ["ANTHROPIC_BASE_URL"]
        assert agent.cloud_provider == "bedrock"

    def test_secret_values_are_never_stored(self) -> None:
        workflow = """
on: push
env:
  GATEWAY_TOKEN: ${{ secrets.GATEWAY_TOKEN }}
jobs:
  agent:
    runs-on: ubuntu-latest
    steps:
      - uses: openai/codex-action@v1
        with:
          openai-api-key: hardcoded-sk-live-value
          prompt: review
        env:
          OPENAI_API_KEY: sk-literal-value
"""
        (agent,) = _detect(workflow)

        assert agent.secret_names == ["GATEWAY_TOKEN"]
        dumped = CiAgentRawItem.build(agent=agent, repository=REPOSITORY, branch="main")
        assert "hardcoded-sk-live-value" not in str(dumped)
        assert "sk-literal-value" not in str(dumped)

    def test_secrets_from_other_steps_are_not_attributed(self) -> None:
        workflow = """
on: push
jobs:
  agent:
    runs-on: ubuntu-latest
    env:
      JOB_TOKEN: ${{ secrets.JOB_TOKEN }}
    steps:
      - uses: actions/checkout@v4
        with:
          token: ${{ secrets.CHECKOUT_TOKEN }}
      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
        env:
          STEP_TOKEN: ${{ secrets.STEP_TOKEN }}
      - run: ./deploy.sh
        env:
          AWS_DEPLOY_KEY: ${{ secrets.AWS_DEPLOY_KEY }}
"""
        (agent,) = _detect(workflow)

        assert agent.secret_names == ["ANTHROPIC_API_KEY", "JOB_TOKEN", "STEP_TOKEN"]

    @pytest.mark.parametrize(
        "env_key,provider",
        [
            ("CLAUDE_CODE_USE_BEDROCK", "bedrock"),
            ("CLAUDE_CODE_USE_VERTEX", "vertex"),
            ("CLAUDE_CODE_USE_FOUNDRY", "foundry"),
        ],
    )
    def test_cloud_provider_from_claude_code_env(
        self, env_key: str, provider: str
    ) -> None:
        workflow = f"""
on: push
jobs:
  agent:
    runs-on: ubuntu-latest
    env:
      {env_key}: "1"
    steps:
      - uses: anthropics/claude-code-action@v1
"""
        (agent,) = _detect(workflow)

        assert agent.cloud_provider == provider

    @pytest.mark.parametrize(
        "uses,provider,vendor,role",
        [
            ("openai/codex-action@v1", "codex-action", "openai", "agent"),
            (
                "google-github-actions/run-gemini-cli@v0",
                "gemini-cli-action",
                "google",
                "agent",
            ),
            (
                "anthropics/claude-code-security-review@main",
                "claude-code-security-review",
                "anthropic",
                "reviewer",
            ),
            (
                "Anthropics/Claude-Code-Action@abc123",
                "claude-code-action",
                "anthropic",
                "agent",
            ),
        ],
    )
    def test_other_agent_actions(
        self, uses: str, provider: str, vendor: str, role: str
    ) -> None:
        workflow = f"""
on: pull_request
jobs:
  agent:
    runs-on: ubuntu-latest
    steps:
      - uses: {uses}
        with:
          prompt: do the thing
"""
        (agent,) = _detect(workflow)

        assert agent.provider == provider
        assert agent.vendor == vendor
        assert agent.role == role

    def test_codex_model_input_and_workflow_name_fallback(self) -> None:
        workflow = """
on: [push, pull_request]
jobs:
  fix:
    runs-on: ubuntu-latest
    steps:
      - uses: openai/codex-action@v1
        with:
          model: gpt-5-codex
          prompt: fix it
"""
        (agent,) = _detect(workflow, path=".github/workflows/codex-fix.yaml")

        assert agent.name == "codex-fix"
        assert agent.model == "gpt-5-codex"
        assert agent.triggers == ["push", "pull_request"]
        assert agent.mode is None

    def test_several_agent_jobs_get_one_entity_per_job(self) -> None:
        workflow = """
on: push
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: anthropics/claude-code-action@v1
  fix:
    runs-on: ubuntu-latest
    steps:
      - uses: openai/codex-action@v1
  lint:
    runs-on: ubuntu-latest
    steps:
      - run: make lint
"""
        agents = _detect(workflow, path=".github/workflows/agents.yml")

        assert {agent.identifier for agent in agents} == {
            "test-org/repo1/.github/workflows/agents.yml:review",
            "test-org/repo1/.github/workflows/agents.yml:fix",
        }
        assert {agent.job for agent in agents} == {"review", "fix"}

    def test_job_display_name_is_the_job_name_or_its_id(self) -> None:
        workflow = """
on: push
jobs:
  review:
    name: Gemini review
    runs-on: ubuntu-latest
    steps:
      - uses: google-github-actions/run-gemini-cli@v0
  fix:
    runs-on: ubuntu-latest
    steps:
      - uses: openai/codex-action@v1
"""
        agents = _detect(workflow)

        assert {agent.job: agent.job_display_name for agent in agents} == {
            "review": "Gemini review",
            "fix": "fix",
        }

    def test_job_display_name_is_unset_when_github_names_the_job_at_run_time(
        self,
    ) -> None:
        workflow = """
on: push
jobs:
  review:
    name: ${{ matrix.model }} review
    runs-on: ubuntu-latest
    steps:
      - uses: openai/codex-action@v1
  fix:
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: openai/codex-action@v1
  triage:
    name: Triage
    strategy:
      matrix: ${{ fromJson(needs.setup.outputs.matrix) }}
    runs-on: ubuntu-latest
    steps:
      - uses: google-github-actions/run-gemini-cli@v0
"""
        agents = _detect(workflow)

        assert {agent.job: agent.job_display_name for agent in agents} == {
            "review": None,
            "fix": None,
            "triage": None,
        }

    def test_single_agent_job_also_records_its_display_name(self) -> None:
        workflow = """
on: push
jobs:
  review:
    name: Codex review
    runs-on: ubuntu-latest
    steps:
      - uses: openai/codex-action@v1
"""
        (agent,) = _detect(workflow)

        assert agent.job is None
        assert agent.job_display_name == "Codex review"

    @pytest.mark.parametrize(
        "workflow",
        [
            # plain script making a single model call
            """
on: push
jobs:
  call:
    runs-on: ubuntu-latest
    env:
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
    steps:
      - run: python call_model.py
""",
            # name only looks like an agent
            """
name: agent-deploy
on: push
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: ./deploy.sh agent
""",
            # lookalike action owner / local action / docker image
            """
on: push
jobs:
  a:
    runs-on: ubuntu-latest
    steps:
      - uses: someone/anthropics/claude-code-action@v1
      - uses: not-anthropics/claude-code-action@v1
      - uses: ./.github/actions/anthropics/claude-code-action
      - uses: docker://anthropics/claude-code-action:latest
""",
        ],
    )
    def test_non_agents_are_ignored(self, workflow: str) -> None:
        assert _detect(workflow) == []

    def test_workflow_without_jobs_or_steps_is_ignored(self) -> None:
        assert (
            _detect(
                "on: push\njobs:\n  a:\n    uses: org/repo/.github/workflows/x.yml@v1\n"
            )
            == []
        )
        assert _detect("name: empty\n") == []

    def test_unparseable_workflow_with_agent_reference_is_unconfirmed(self) -> None:
        content = (
            "on: push\njobs: [unbalanced\n  - uses: anthropics/claude-code-action@v1"
        )
        parsed = parse_content(content, WORKFLOW_PATH)
        assert isinstance(parsed, str)

        (agent,) = detect_workflow_agents(
            path=WORKFLOW_PATH, content=parsed, repo_full_name="test-org/repo1"
        )

        assert agent.detection == "unconfirmed"
        assert agent.provider == "claude-code-action"
        assert agent.identifier == "test-org/repo1/.github/workflows/claude.yml"
        assert agent.triggers == []
        assert agent.secret_names == []

    @pytest.mark.parametrize(
        "uses",
        [
            "someone/anthropics/claude-code-action@v1",
            "not-anthropics/claude-code-action@v1",
            "./.github/actions/anthropics/claude-code-action",
            "docker://anthropics/claude-code-action:latest",
        ],
    )
    def test_unparseable_workflow_with_lookalike_reference_is_ignored(
        self, uses: str
    ) -> None:
        content = f"on: push\njobs: [unbalanced\n  - uses: {uses}"
        parsed = parse_content(content, WORKFLOW_PATH)
        assert isinstance(parsed, str)

        assert (
            detect_workflow_agents(
                path=WORKFLOW_PATH, content=parsed, repo_full_name="test-org/repo1"
            )
            == []
        )

    def test_unparseable_workflow_without_agent_reference_is_ignored(self) -> None:
        assert (
            detect_workflow_agents(
                path=WORKFLOW_PATH,
                content="not: [valid",
                repo_full_name="test-org/repo1",
            )
            == []
        )

    def test_multi_document_yaml_uses_the_workflow_document(self) -> None:
        content = [
            {"unrelated": True},
            {
                "on": "push",
                "jobs": {
                    "a": {
                        "runs-on": "ubuntu-latest",
                        "steps": [{"uses": "openai/codex-action@v1"}],
                    }
                },
            },
        ]
        (agent,) = detect_workflow_agents(
            path=WORKFLOW_PATH, content=content, repo_full_name="test-org/repo1"
        )
        assert agent.provider == "codex-action"

    def test_long_prompts_are_truncated(self) -> None:
        workflow = (
            "on: push\njobs:\n  a:\n    steps:\n"
            "      - uses: anthropics/claude-code-action@v1\n"
            f"        with:\n          prompt: {'x' * 20_000}\n"
        )
        (agent,) = _detect(workflow)
        assert agent.prompt is not None
        assert len(agent.prompt) == 10_000


class TestParseClaudeArgs:
    def test_parses_flags_in_all_forms(self) -> None:
        parsed = parse_claude_args(
            "--model=claude-opus-5-5 --allowed-tools Read Edit "
            '--allowedTools "Bash(npm run build,test),Grep" '
            "--mcp-config=a.json --mcp-config b.json --max-turns 5"
        )
        assert parsed == {
            "model": "claude-opus-5-5",
            "allowed_tools": ["Read", "Edit", "Bash(npm run build,test)", "Grep"],
            "mcp_config": ["a.json", "b.json"],
        }

    def test_inline_mcp_config_never_stores_secrets(self) -> None:
        inline = (
            '{"mcpServers": {"gh": {"url": "https://x", '
            '"headers": {"Authorization": "Bearer ghp_SECRET"}}, '
            '"db": {"env": {"KEY": "SECRET2"}}}}'
        )
        parsed = parse_claude_args(f"--mcp-config a.json --mcp-config '{inline}'")
        assert parsed["mcp_config"] == ["a.json", "<inline-mcp-config>: gh, db"]
        assert "SECRET" not in str(parsed)

    def test_malformed_or_unnamed_inline_mcp_config_is_a_placeholder(self) -> None:
        parsed = parse_claude_args(
            "--mcp-config '{\"token\": \"SECRET\"' --mcp-config '{}'"
        )
        assert parsed["mcp_config"] == ["<inline-mcp-config>"] * 2

    def test_unparseable_quoting_drops_mcp_config(self) -> None:
        parsed = parse_claude_args(
            '--model opus --mcp-config \'{"env": {"K": "SECRET"}}'
        )
        assert parsed["model"] == "opus"
        assert parsed["mcp_config"] == []

    @pytest.mark.parametrize("value", [None, "", "   ", 42, {"a": 1}])
    def test_ignores_missing_or_invalid_input(self, value: Any) -> None:
        assert parse_claude_args(value) == {
            "model": None,
            "allowed_tools": [],
            "mcp_config": [],
        }

    def test_short_flag_ends_previous_flag_values(self) -> None:
        parsed = parse_claude_args('--allowedTools Read -p "do it" --mcp-config a.json')
        assert parsed["allowed_tools"] == ["Read"]
        assert parsed["mcp_config"] == ["a.json"]

    def test_space_separated_tools_in_one_value(self) -> None:
        parsed = parse_claude_args('--allowedTools "Bash(git log:*) Read, Edit"')
        assert parsed["allowed_tools"] == ["Bash(git log:*)", "Read", "Edit"]

    def test_empty_model_flag_keeps_earlier_model(self) -> None:
        assert parse_claude_args("--model opus --model")["model"] == "opus"

    def test_unbalanced_quotes_fall_back_to_whitespace_split(self) -> None:
        assert parse_claude_args('--model "claude-sonnet-5-5')["model"] == (
            '"claude-sonnet-5-5'
        )


class TestParseCopilotSetupSteps:
    def test_reads_runner_and_timeout_from_the_setup_job(self) -> None:
        content = (
            "jobs:\n"
            "  copilot-setup-steps:\n"
            "    runs-on: ubuntu-4-core\n"
            "    timeout-minutes: 45\n"
        )

        assert parse_copilot_setup_steps(content) == CopilotSetupSteps(
            runs_on="ubuntu-4-core",
            timeout_minutes=45,
        )

    @pytest.mark.parametrize(
        "content",
        [
            None,
            "jobs: [oops",
            "jobs:\n  other-job:\n    runs-on: ubuntu-latest\n",
            "just a string",
        ],
    )
    def test_missing_or_unusable_file_yields_empty_settings(self, content: Any) -> None:
        assert parse_copilot_setup_steps(content) == CopilotSetupSteps()


class TestDetectCopilotProfile:
    def _detect(
        self, content: Any, path: str = ".github/agents/reviewer.agent.md"
    ) -> CiAgent | None:
        return detect_copilot_profile(
            path=path, content=content, repo_full_name="test-org/repo1", blob_sha="sha1"
        )

    def test_profile_with_frontmatter(self) -> None:
        agent = self._detect(
            "---\n"
            "name: Security Reviewer\n"
            "description: Reviews PRs for security issues\n"
            "model: gpt-5\n"
            "tools: [read, search]\n"
            "mcp-servers:\n"
            "  port:\n"
            "    type: http\n"
            "    url: https://mcp.port.io/v1\n"
            "---\n"
            "You review pull requests.\n"
        )

        assert agent is not None
        assert agent.identifier == "test-org/repo1/.github/agents/reviewer.agent.md"
        assert agent.name == "Security Reviewer"
        assert agent.provider == "copilot-agent-profile"
        assert agent.vendor == "github"
        assert agent.detection == "confirmed"
        assert agent.model == "gpt-5"
        assert agent.allowed_tools == ["read", "search"]
        assert agent.declared_mcp_servers == ["port"]
        assert agent.prompt == "You review pull requests.\n"
        assert agent.blob_sha == "sha1"

    def test_name_falls_back_to_file_name(self) -> None:
        agent = self._detect(
            "---\ndescription: Does things\n---\nbody", path=".github/agents/helper.md"
        )
        assert agent is not None
        assert agent.name == "helper"

    def test_missing_description_is_not_a_profile(self) -> None:
        assert self._detect("---\nname: x\n---\nbody") is None

    def test_setup_steps_are_copied_onto_the_agent(self) -> None:
        agent = detect_copilot_profile(
            path=".github/agents/a.agent.md",
            content="---\ndescription: d\n---\nbody",
            repo_full_name="test-org/repo1",
            setup_steps=CopilotSetupSteps(runs_on="self-hosted", timeout_minutes=20),
        )

        assert agent is not None
        assert (agent.runs_on, agent.timeout_minutes) == ("self-hosted", 20)

    def test_unconfirmed_profile_also_gets_setup_steps(self) -> None:
        agent = detect_copilot_profile(
            path=".github/agents/a.agent.md",
            content="---\n: : [bad\n---\nbody",
            repo_full_name="test-org/repo1",
            setup_steps=CopilotSetupSteps(runs_on="self-hosted", timeout_minutes=20),
        )

        assert agent is not None
        assert agent.detection == "unconfirmed"
        assert agent.runs_on == "self-hosted"

    def test_broken_frontmatter_is_unconfirmed(self) -> None:
        agent = self._detect("---\n: : [bad\n---\nbody")

        assert agent is not None
        assert agent.detection == "unconfirmed"
        assert agent.name == "reviewer"

    @pytest.mark.parametrize(
        "content",
        [
            "no frontmatter at all",
            "# Agents\n\nDocs for the agents in this folder.",
            "---\njust a string\n---\nbody",
            "---\n- a\n- list\n---\nbody",
        ],
    )
    def test_plain_markdown_is_not_a_profile(self, content: str) -> None:
        assert self._detect(content, path=".github/agents/README.md") is None

    def test_non_text_content_is_ignored(self) -> None:
        assert self._detect({"description": "x"}) is None


def test_path_helpers() -> None:
    assert is_workflow_path(".github/workflows/a.yml")
    assert is_workflow_path(".github/workflows/a.yaml")
    assert not is_workflow_path(".github/agents/a.md")
    assert is_copilot_profile_path(".github/agents/a.agent.md")
    assert is_copilot_profile_path("agents/a.md")
    assert not is_copilot_profile_path(".github/workflows/a.md")
    assert not is_copilot_profile_path(".github/agents/a.yml")


def test_ci_agent_raw_item_build_shape() -> None:
    (agent,) = _detect(INTERACTIVE)
    item = CiAgentRawItem.build(
        agent=agent, repository=REPOSITORY, branch="main", organization="acme"
    )

    assert item["ci_agent"]["identifier"] == agent.identifier
    assert item["__repository"] == REPOSITORY
    assert item["__branch"] == "main"
    assert item["__organization"] == "acme"
