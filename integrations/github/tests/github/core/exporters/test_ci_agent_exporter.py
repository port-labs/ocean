import base64
from typing import Any
from urllib.parse import unquote
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.ci_agent_exporter.core import CiAgentExporter
from github.core.exporters.file_exporter.core import RestFileExporter
from github.core.options import FileSearchOptions, ListFileSearchOptions
from port_ocean.context.event import event_context
from port_ocean.exceptions.core import OceanAbortException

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


def _contents_api(
    files: dict[str, Any],
    requests: list[tuple[str, Any]] | None = None,
    blobs: dict[str, str] | None = None,
) -> Any:
    """A fake ``send_api_request`` serving the Contents and Git blob APIs.

    ``files`` maps a path to its text, to a response dict, or to an exception
    to raise. Missing paths answer ``{}``, as the client does for an ignored 404.
    """

    async def send_api_request(resource: str, params: Any = None, **_: Any) -> Any:
        if requests is not None:
            requests.append((resource, params))
        if "/git/blobs/" in resource:
            text = (blobs or {})[resource.rsplit("/", 1)[-1]]
            return {
                "content": base64.b64encode(text.encode()).decode(),
                "encoding": "base64",
            }
        path = unquote(resource.split("/contents/", 1)[1])
        value = files.get(path)
        if isinstance(value, Exception):
            raise value
        if isinstance(value, dict):
            return value
        if value is None:
            return {}
        return {
            "type": "file",
            "sha": "abc",
            "encoding": "base64",
            "content": base64.b64encode(value.encode()).decode(),
        }

    return send_api_request


async def _agents(
    exporter: CiAgentExporter, *file_objects: dict[str, Any]
) -> list[dict[str, Any]]:
    async def fake_files(
        _self: RestFileExporter, _options: Any
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        yield list(file_objects)

    with patch.object(RestFileExporter, "get_paginated_resources", fake_files):
        return [
            item
            async for batch in exporter.get_paginated_resources(
                _search_options(".github/workflows/*.yml")
            )
            for item in batch
        ]


SDK_SCRIPT = 'import { query } from "@anthropic-ai/claude-agent-sdk"'


class TestRelatedFiles:
    async def test_script_is_fetched_once_from_the_synced_branch(
        self, rest_client: GithubRestClient
    ) -> None:
        requests: list[tuple[str, Any]] = []
        api = _contents_api({"scripts/claude-agent.mjs": SDK_SCRIPT}, requests)
        with patch.object(rest_client, "send_api_request", api):
            items = await _agents(
                CiAgentExporter(rest_client),
                _file_object(".github/workflows/a.yml", SDK_WORKFLOW),
                _file_object(".github/workflows/b.yml", SDK_WORKFLOW),
            )

        assert [item["ci_agent"]["provider"] for item in items] == [
            "claude-agent-sdk",
            "claude-agent-sdk",
        ]
        assert items[0]["ci_agent"]["entrypoint"] == "scripts/claude-agent.mjs"
        assert len(requests) == 1
        resource, params = requests[0]
        assert resource.endswith("/contents/scripts/claude-agent.mjs")
        assert params == {"ref": "main"}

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
        api = _contents_api({".github/actions/agent/action.yaml": action})
        with patch.object(rest_client, "send_api_request", api):
            [item] = await _agents(
                CiAgentExporter(rest_client),
                _file_object(".github/workflows/a.yml", workflow),
            )
        assert item["ci_agent"]["provider"] == "codex-action"
        assert item["ci_agent"]["source_path"] == ".github/actions/agent/action.yaml"
        assert item["ci_agent"]["secret_names"] == ["OPENAI_API_KEY"]

    @pytest.mark.parametrize("status", [403, 502])
    async def test_failed_fetch_fails_the_kind_instead_of_dropping_agents(
        self, rest_client: GithubRestClient, status: int
    ) -> None:
        # A forbidden or failed read must not look like "no agent here": that
        # would let the resync delete the agent. Failing the kind skips the
        # delete phase.
        error = httpx.HTTPStatusError(
            str(status),
            request=httpx.Request("GET", "https://api.github.com"),
            response=httpx.Response(status),
        )
        api = _contents_api({"scripts/claude-agent.mjs": error})
        with (
            patch.object(rest_client, "send_api_request", api),
            pytest.raises(httpx.HTTPStatusError),
        ):
            await _agents(
                CiAgentExporter(rest_client),
                _file_object(".github/workflows/sdk.yml", SDK_WORKFLOW),
                _file_object(".github/workflows/claude.yml", CLAUDE_WORKFLOW),
            )

    async def test_large_file_is_read_as_a_blob(
        self, rest_client: GithubRestClient
    ) -> None:
        exporter = CiAgentExporter(rest_client)
        large = {"type": "file", "sha": "b1", "encoding": "none", "content": ""}
        api = _contents_api(
            {"scripts/claude-agent.mjs": large}, blobs={"b1": SDK_SCRIPT}
        )
        with patch.object(rest_client, "send_api_request", api):
            [item] = await _agents(
                exporter, _file_object(".github/workflows/a.yml", SDK_WORKFLOW)
            )
        assert item["ci_agent"]["provider"] == "claude-agent-sdk"

    async def test_directory_is_not_a_script(
        self, rest_client: GithubRestClient
    ) -> None:
        api = _contents_api({"scripts/claude-agent.mjs": {"type": "dir"}})
        with patch.object(rest_client, "send_api_request", api):
            items = await _agents(
                CiAgentExporter(rest_client),
                _file_object(".github/workflows/a.yml", SDK_WORKFLOW),
            )
        assert items == []


class TestIncrementalChanges:
    @pytest.mark.parametrize(
        ("changed", "expected"),
        [
            ({".github/workflows/agent.yml"}, True),
            ({"scripts/claude-agent.mjs"}, True),
            ({".github/actions/agent/action.yml"}, True),
            ({".github/workflows/weekly.md"}, True),
            ({"README.md"}, False),
            ({"docs/agents.md"}, False),
        ],
    )
    def test_workflow_is_re_read_when_a_related_file_changes(
        self, rest_client: GithubRestClient, changed: set[str], expected: bool
    ) -> None:
        exporter = CiAgentExporter(rest_client)
        assert exporter._changed(".github/workflows/agent.yml", changed) is expected

    def test_profiles_only_follow_their_own_changes(
        self, rest_client: GithubRestClient
    ) -> None:
        exporter = CiAgentExporter(rest_client)
        profile = ".github/agents/reviewer.agent.md"
        assert exporter._changed(profile, {"scripts/a.mjs"}) is False
        assert exporter._changed(profile, {profile}) is True


async def test_unread_workflow_fails_the_kind(rest_client: GithubRestClient) -> None:
    large_workflow = {
        "type": "blob",
        "path": ".github/workflows/claude.yml",
        "size": 200_000,
        "sha": "abc",
    }
    exporter = CiAgentExporter(rest_client)
    with (
        patch(
            "github.core.exporters.file_exporter.core.get_repository_metadata",
            AsyncMock(return_value=TEST_REPOSITORY),
        ),
        patch.object(
            exporter,
            "get_tree_recursive",
            AsyncMock(return_value=([large_workflow], False)),
        ),
        patch.object(exporter, "get_resource", AsyncMock(return_value=None)),
    ):
        async with event_context("test_event"):
            with pytest.raises(OceanAbortException) as exc_info:
                async for _ in exporter.get_paginated_resources(
                    _search_options(".github/workflows/*.yml")
                ):
                    pass

    assert "test-org/repo1/.github/workflows/claude.yml" in str(exc_info.value)
