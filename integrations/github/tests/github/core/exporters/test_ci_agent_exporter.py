from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import patch

from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.ci_agent_exporter.core import CiAgentExporter
from github.core.exporters.file_exporter.core import RestFileExporter
from github.core.options import FileSearchOptions, ListFileSearchOptions

TEST_REPOSITORY = {"name": "repo1", "full_name": "test-org/repo1"}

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
    rest_client: GithubRestClient, files: list[dict[str, Any]]
) -> list[list[dict[str, Any]]]:
    async def fake_files(
        _self: RestFileExporter, _options: Any
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        yield files

    exporter = CiAgentExporter(rest_client)
    with patch.object(RestFileExporter, "get_paginated_resources", fake_files):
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
