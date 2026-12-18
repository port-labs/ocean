from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.ci_agent_exporter.core import CiAgentExporter
from github.core.exporters.file_exporter.core import RestFileExporter
from github.core.options import FileSearchOptions, ListFileSearchOptions

TEST_REPOSITORY = {
    "name": "repo1",
    "full_name": "test-org/repo1",
    "default_branch": "main",
}

CLAUDE_WORKFLOW = {
    "name": "Claude",
    "on": {"issue_comment": {"types": ["created"]}},
    "jobs": {
        "claude": {
            "runs-on": "ubuntu-latest",
            "steps": [
                {"uses": "actions/checkout@v4"},
                {"uses": "anthropics/claude-code-action@v1"},
            ],
        }
    },
}


def _search_options(*paths: str) -> list[ListFileSearchOptions]:
    return [
        ListFileSearchOptions(
            organization="test-org",
            repo_name="repo1",
            files=[
                FileSearchOptions(
                    organization="test-org", path=path, skip_parsing=False
                )
                for path in paths
            ],
        )
    ]


def _file_object(
    path: str, content: Any, metadata: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "organization": "test-org",
        "content": content,
        "repository": TEST_REPOSITORY,
        "branch": "main",
        "path": path,
        "name": path.rsplit("/", 1)[-1],
        "metadata": metadata if metadata is not None else {},
    }


async def _collect(
    rest_client: GithubRestClient,
    files: list[dict[str, Any]],
    setup_steps: str | None = None,
) -> list[list[dict[str, Any]]]:
    async def fake_files(
        _self: RestFileExporter, _options: Any
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        yield files

    async def fake_get_resource(_self: RestFileExporter, _options: Any) -> Any:
        return None if setup_steps is None else {"content": setup_steps}

    exporter = CiAgentExporter(rest_client)
    with (
        patch.object(RestFileExporter, "get_paginated_resources", fake_files),
        patch.object(RestFileExporter, "get_resource", fake_get_resource),
    ):
        return [
            batch
            async for batch in exporter.get_paginated_resources(
                _search_options(".github/workflows/*.yml")
            )
        ]


class TestCiAgentExporter:
    async def test_emits_only_files_that_define_an_agent(
        self, rest_client: GithubRestClient
    ) -> None:
        batches = await _collect(
            rest_client,
            [
                _file_object(
                    ".github/workflows/claude.yml",
                    CLAUDE_WORKFLOW,
                    {"sha": "abc"},
                ),
                _file_object(
                    ".github/workflows/ci.yml",
                    {"on": "push", "jobs": {"t": {"steps": [{"run": "make test"}]}}},
                ),
                _file_object(
                    ".github/agents/reviewer.agent.md",
                    "---\ndescription: Reviews code\n---\nReview carefully.",
                ),
                _file_object(".github/workflows/README.md", "# not an agent"),
            ],
        )

        assert len(batches) == 1
        items = {item["ci_agent"]["identifier"]: item for item in batches[0]}
        assert set(items) == {
            "test-org/repo1/.github/workflows/claude.yml",
            "test-org/repo1/.github/agents/reviewer.agent.md",
        }

        workflow_item = items["test-org/repo1/.github/workflows/claude.yml"]
        assert workflow_item["ci_agent"]["provider"] == "claude-code-action"
        assert workflow_item["ci_agent"]["blob_sha"] == "abc"
        assert workflow_item["__repository"] == TEST_REPOSITORY
        assert workflow_item["__branch"] == "main"
        assert workflow_item["__organization"] == "test-org"

        profile_item = items["test-org/repo1/.github/agents/reviewer.agent.md"]
        assert profile_item["ci_agent"]["provider"] == "copilot-agent-profile"

    async def test_same_repo_name_in_two_orgs_gets_distinct_identifiers(
        self, rest_client: GithubRestClient
    ) -> None:
        path = ".github/workflows/claude.yml"
        other_org_file = {
            **_file_object(path, CLAUDE_WORKFLOW),
            "organization": "other-org",
            "repository": {"name": "repo1", "full_name": "other-org/repo1"},
        }

        batches = await _collect(
            rest_client, [_file_object(path, CLAUDE_WORKFLOW), other_org_file]
        )

        assert {item["ci_agent"]["identifier"] for item in batches[0]} == {
            "test-org/repo1/.github/workflows/claude.yml",
            "other-org/repo1/.github/workflows/claude.yml",
        }

    async def test_yields_nothing_when_no_file_is_an_agent(
        self, rest_client: GithubRestClient
    ) -> None:
        batches = await _collect(
            rest_client,
            [
                _file_object(
                    ".github/workflows/ci.yml",
                    {"on": "push", "jobs": {"t": {"steps": [{"run": "make"}]}}},
                ),
                _file_object(".github/workflows/broken.yml", "not: [valid"),
            ],
        )

        assert batches == []

    async def test_unparseable_workflow_with_agent_reference_is_unconfirmed(
        self, rest_client: GithubRestClient
    ) -> None:
        batches = await _collect(
            rest_client,
            [
                _file_object(
                    ".github/workflows/claude.yml",
                    "jobs: [oops\n- uses: anthropics/claude-code-action@v1",
                )
            ],
        )

        assert len(batches) == 1
        (item,) = batches[0]
        assert item["ci_agent"]["detection"] == "unconfirmed"
        assert item["ci_agent"]["path"] == ".github/workflows/claude.yml"


SETUP_STEPS = """
name: Copilot Setup Steps
on: workflow_dispatch
jobs:
  copilot-setup-steps:
    runs-on: ubuntu-4-core
    timeout-minutes: 45
    steps:
      - uses: actions/checkout@v4
"""

PROFILE = ".github/agents/reviewer.agent.md"
PROFILE_CONTENT = "---\ndescription: Reviews code\n---\nReview carefully."


class TestCopilotSetupSteps:
    async def test_runner_and_timeout_are_attached_to_copilot_agents(
        self, rest_client: GithubRestClient
    ) -> None:
        batches = await _collect(
            rest_client,
            [
                _file_object(PROFILE, PROFILE_CONTENT),
                _file_object(".github/agents/other.agent.md", PROFILE_CONTENT),
            ],
            setup_steps=SETUP_STEPS,
        )

        agents = [item["ci_agent"] for item in batches[0]]
        assert len(agents) == 2
        assert {a["runs_on"] for a in agents} == {"ubuntu-4-core"}
        assert {a["timeout_minutes"] for a in agents} == {45}

    async def test_missing_setup_file_leaves_fields_empty(
        self, rest_client: GithubRestClient
    ) -> None:
        batches = await _collect(
            rest_client, [_file_object(PROFILE, PROFILE_CONTENT)], setup_steps=None
        )

        agent = batches[0][0]["ci_agent"]
        assert agent["runs_on"] is None
        assert agent["timeout_minutes"] is None

    async def test_unparseable_setup_file_leaves_fields_empty(
        self, rest_client: GithubRestClient
    ) -> None:
        batches = await _collect(
            rest_client,
            [_file_object(PROFILE, PROFILE_CONTENT)],
            setup_steps="jobs: [oops",
        )

        assert batches[0][0]["ci_agent"]["runs_on"] is None

    async def test_setup_file_alone_is_not_an_agent(
        self, rest_client: GithubRestClient
    ) -> None:
        batches = await _collect(
            rest_client,
            [_file_object(".github/workflows/copilot-setup-steps.yml", SETUP_STEPS)],
            setup_steps=SETUP_STEPS,
        )

        assert batches == []

    async def test_workflow_agents_keep_their_own_runner(
        self, rest_client: GithubRestClient
    ) -> None:
        batches = await _collect(
            rest_client,
            [_file_object(".github/workflows/claude.yml", CLAUDE_WORKFLOW)],
            setup_steps=SETUP_STEPS,
        )

        assert batches[0][0]["ci_agent"]["runs_on"] == "ubuntu-latest"

    async def test_setup_steps_are_fetched_from_default_branch(
        self, rest_client: GithubRestClient
    ) -> None:
        profile_on_feature = {
            **_file_object(PROFILE, PROFILE_CONTENT),
            "branch": "feature",
            "repository": {**TEST_REPOSITORY, "default_branch": "main"},
        }

        async def fake_files(
            _self: RestFileExporter, _options: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            yield [profile_on_feature]

        get_resource = AsyncMock(return_value={"content": SETUP_STEPS})
        exporter = CiAgentExporter(rest_client)
        with (
            patch.object(RestFileExporter, "get_paginated_resources", fake_files),
            patch.object(RestFileExporter, "get_resource", get_resource),
        ):
            batches = [
                batch
                async for batch in exporter.get_paginated_resources(
                    _search_options(".github/workflows/*.yml")
                )
            ]

        assert batches[0][0]["ci_agent"]["runs_on"] == "ubuntu-4-core"
        assert batches[0][0]["__branch"] == "feature"
        (options,) = get_resource.call_args.args
        assert options["branch"] == "main"
        assert options["file_path"] == ".github/workflows/copilot-setup-steps.yml"


SDK_WORKFLOW = {
    "on": "workflow_dispatch",
    "jobs": {
        "agent": {
            "runs-on": "ubuntu-latest",
            "env": {"ANTHROPIC_API_KEY": "${{ secrets.ANTHROPIC_API_KEY }}"},
            "steps": [{"run": "node scripts/claude-agent.mjs"}],
        }
    },
}


class TestRelatedFiles:
    async def test_script_is_fetched_once_from_the_synced_branch(
        self, rest_client: GithubRestClient
    ) -> None:
        requested: list[Any] = []

        async def fake_files(
            _self: RestFileExporter, _options: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            yield [
                _file_object(".github/workflows/a.yml", SDK_WORKFLOW),
                _file_object(".github/workflows/b.yml", SDK_WORKFLOW),
            ]

        async def fake_get_resource(_self: RestFileExporter, options: Any) -> Any:
            requested.append(options)
            return {"content": 'import { query } from "@anthropic-ai/claude-agent-sdk"'}

        exporter = CiAgentExporter(rest_client)
        with (
            patch.object(RestFileExporter, "get_paginated_resources", fake_files),
            patch.object(RestFileExporter, "get_resource", fake_get_resource),
        ):
            batches = [
                batch
                async for batch in exporter.get_paginated_resources(
                    _search_options(".github/workflows/*.yml")
                )
            ]

        assert [item["ci_agent"]["provider"] for item in batches[0]] == [
            "claude-agent-sdk",
            "claude-agent-sdk",
        ]
        assert batches[0][0]["ci_agent"]["entrypoint"] == "scripts/claude-agent.mjs"
        assert len(requested) == 1
        assert requested[0]["file_path"] == "scripts/claude-agent.mjs"
        assert requested[0]["branch"] == "main"

    async def test_local_action_falls_back_to_action_yaml(
        self, rest_client: GithubRestClient
    ) -> None:
        workflow = {
            "on": "push",
            "jobs": {
                "a": {
                    "steps": [
                        {
                            "uses": "./.github/actions/agent",
                            "with": {"key": "${{ secrets.OPENAI_API_KEY }}"},
                        }
                    ]
                }
            },
        }
        action = (
            "runs:\n  using: composite\n  steps:\n    - uses: openai/codex-action@v1\n"
        )

        async def fake_get_resource(_self: RestFileExporter, options: Any) -> Any:
            if options["file_path"].endswith("action.yaml"):
                return {"content": action}
            return None

        async def fake_files(
            _self: RestFileExporter, _options: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            yield [_file_object(".github/workflows/a.yml", workflow)]

        exporter = CiAgentExporter(rest_client)
        with (
            patch.object(RestFileExporter, "get_paginated_resources", fake_files),
            patch.object(RestFileExporter, "get_resource", fake_get_resource),
        ):
            [[item]] = [
                batch
                async for batch in exporter.get_paginated_resources(
                    _search_options(".github/workflows/*.yml")
                )
            ]
        assert item["ci_agent"]["provider"] == "codex-action"
        assert item["ci_agent"]["source_path"] == ".github/actions/agent/action.yaml"
        assert item["ci_agent"]["secret_names"] == ["OPENAI_API_KEY"]

    async def test_failed_fetch_does_not_stop_the_resync(
        self, rest_client: GithubRestClient
    ) -> None:
        async def fake_files(
            _self: RestFileExporter, _options: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            yield [
                _file_object(".github/workflows/sdk.yml", SDK_WORKFLOW),
                _file_object(".github/workflows/claude.yml", CLAUDE_WORKFLOW),
            ]

        async def failing_get_resource(_self: RestFileExporter, _options: Any) -> Any:
            raise RuntimeError("502 Bad Gateway")

        exporter = CiAgentExporter(rest_client)
        with (
            patch.object(RestFileExporter, "get_paginated_resources", fake_files),
            patch.object(RestFileExporter, "get_resource", failing_get_resource),
        ):
            [[item]] = [
                batch
                async for batch in exporter.get_paginated_resources(
                    _search_options(".github/workflows/*.yml")
                )
            ]
        assert item["ci_agent"]["provider"] == "claude-code-action"
