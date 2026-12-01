from typing import Literal
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from port_ocean.core.handlers.webhook.webhook_event import (
    WebhookEvent,
    WebhookEventRawResults,
)
from port_ocean.core.handlers.port_app_config.models import (
    PortResourceConfig,
    EntityMapping,
    MappingsConfig,
)

from github.webhook.webhook_processors.pull_request_webhook_processor import (
    PullRequestWebhookProcessor,
)
from github.helpers.utils import ObjectKind
from github.webhook.events import PULL_REQUEST_EVENTS
from github.core.options import SinglePullRequestOptions
from integration import GithubPullRequestSelector, GithubPullRequestConfig


@pytest.fixture
def pull_request_webhook_processor(
    mock_webhook_event: WebhookEvent,
) -> PullRequestWebhookProcessor:
    return PullRequestWebhookProcessor(event=mock_webhook_event)


@pytest.fixture
def resource_config() -> GithubPullRequestConfig:
    return GithubPullRequestConfig(
        kind=ObjectKind.PULL_REQUEST,
        selector=GithubPullRequestSelector(
            query="true",
            states=["open"],
            api="rest",
        ),
        port=PortResourceConfig(
            entity=MappingsConfig(
                mappings=EntityMapping(
                    identifier=".head.repo.name + (.id|tostring)",
                    title=".title",
                    blueprint='"githubPullRequest"',
                    properties={},
                )
            )
        ),
    )


@pytest.mark.asyncio
class TestPullRequestWebhookProcessor:
    async def test_should_process_event_valid(
        self, pull_request_webhook_processor: PullRequestWebhookProcessor
    ) -> None:
        mock_event = MagicMock(spec=WebhookEvent)
        mock_event.headers = {"x-github-event": "pull_request"}
        mock_event.payload = {"action": "opened"}

        assert (
            await pull_request_webhook_processor._should_process_event(mock_event)
            is True
        )

    async def test_should_process_event_invalid(
        self, pull_request_webhook_processor: PullRequestWebhookProcessor
    ) -> None:
        mock_event = MagicMock(spec=WebhookEvent)
        mock_event.headers = {"x-github-event": "some_other_event"}

        assert (
            await pull_request_webhook_processor._should_process_event(mock_event)
            is False
        )

    async def test_get_matching_kinds(
        self, pull_request_webhook_processor: PullRequestWebhookProcessor
    ) -> None:
        mock_event = MagicMock(spec=WebhookEvent)

        kinds = await pull_request_webhook_processor.get_matching_kinds(mock_event)
        assert kinds == [ObjectKind.PULL_REQUEST]

    async def test_validate_payload_valid(
        self, pull_request_webhook_processor: PullRequestWebhookProcessor
    ) -> None:

        # Valid upsert payload
        for action in PULL_REQUEST_EVENTS:
            payload = {
                "action": action,
                "pull_request": {"number": 101},
                "repository": {"name": "test-repo"},
            }
            assert (
                await pull_request_webhook_processor._validate_payload(payload) is True
            )

    async def test_validate_payload_invalid(
        self, pull_request_webhook_processor: PullRequestWebhookProcessor
    ) -> None:

        # Missing pull_request
        payload = {"action": "opened", "repository": {"name": "test-repo"}}
        assert await pull_request_webhook_processor._validate_payload(payload) is False

        # Missing pull request number
        payload = {
            "action": "opened",
            "pull_request": {},
            "repository": {"name": "test-repo"},
        }
        assert await pull_request_webhook_processor._validate_payload(payload) is False

    @pytest.mark.parametrize(
        "selector_states,action,expected_update,expected_delete",
        [
            (["open"], "opened", True, False),  # open allowed
            (["open"], "closed", False, True),  # closed not in states → delete
            (
                ["closed"],
                "opened",
                False,
                True,
            ),  # open state excluded by states → delete
            (["closed"], "closed", True, False),  # closed allowed → update
            (["open", "closed"], "closed", True, False),  # both allowed → update
        ],
    )
    async def test_handle_event_with_selector_states(
        self,
        selector_states: list[Literal["open", "closed"]],
        action: str,
        expected_update: bool,
        expected_delete: bool,
        resource_config: GithubPullRequestConfig,
        pull_request_webhook_processor: PullRequestWebhookProcessor,
    ) -> None:
        resource_config.selector.states = selector_states

        pr_data = {
            "id": 1,
            "number": 101,
            "title": "Test PR",
            "state": "open" if action == "opened" else "closed",
        }
        repo_data = {"name": "test-repo", "full_name": "test-org/test-repo"}
        payload = {
            "action": action,
            "pull_request": pr_data,
            "repository": repo_data,
            "organization": {"login": "test-org"},
        }

        updated_pr_data = {**pr_data, "additional_data": "from_api"}
        mock_exporter = AsyncMock()
        mock_exporter.get_resource.return_value = updated_pr_data

        with patch(
            "github.core.exporters.pull_request_exporter.fetch.RestPullRequestExporter",
            return_value=mock_exporter,
        ):
            result = await pull_request_webhook_processor.handle_event(
                payload, resource_config
            )

            assert isinstance(result, WebhookEventRawResults)

            if expected_update:
                assert result.updated_raw_results == [updated_pr_data]
                assert result.deleted_raw_results == []
                mock_exporter.get_resource.assert_called_once_with(
                    SinglePullRequestOptions(
                        organization="test-org",
                        repo_name="test-repo",
                        pr_number=101,
                        repo=None,
                        enrich_with_first_commit=False,
                        exclude_graphql_fields=[],
                        include_required_checks_status=False,
                        excluded_required_checks=[],
                        include_comments=False,
                        include_commits=False,
                    )
                )
            elif expected_delete:
                assert result.updated_raw_results == []
                if action == "closed":
                    # Early delete path uses payload PR data enriched with metadata
                    assert result.deleted_raw_results == [
                        {**pr_data, "__organization": "test-org"}
                    ]
                    mock_exporter.get_resource.assert_not_called()
                else:
                    # Post-fetch delete: fetched state excluded by selector
                    assert result.deleted_raw_results == [updated_pr_data]
                    mock_exporter.get_resource.assert_called_once()

    async def test_handle_event_passes_excluded_graphql_fields_when_configured(
        self,
        pull_request_webhook_processor: PullRequestWebhookProcessor,
        resource_config: GithubPullRequestConfig,
    ) -> None:
        resource_config.selector.api = "graphql"
        resource_config.selector.exclude_graphql_fields = ["additions", "changedFiles"]

        pr_data = {"id": 1, "number": 101, "title": "Test PR", "state": "open"}
        repo_data = {"name": "test-repo", "full_name": "test-org/test-repo"}
        payload = {
            "action": "opened",
            "pull_request": pr_data,
            "repository": repo_data,
            "organization": {"login": "test-org"},
        }

        updated_pr_data = {**pr_data, "additional_data": "from_api"}
        mock_exporter = AsyncMock()
        mock_exporter.get_resource.return_value = updated_pr_data

        with patch(
            "github.core.exporters.pull_request_exporter.fetch.GraphQLPullRequestExporter",
            return_value=mock_exporter,
        ):
            result = await pull_request_webhook_processor.handle_event(
                payload, resource_config
            )

        assert isinstance(result, WebhookEventRawResults)
        assert result.updated_raw_results == [updated_pr_data]
        mock_exporter.get_resource.assert_called_once()
        called_opts = mock_exporter.get_resource.call_args.args[0]
        assert called_opts["exclude_graphql_fields"] == ["additions", "changedFiles"]

    async def test_handle_event_treats_graphql_merged_as_closed(
        self,
        pull_request_webhook_processor: PullRequestWebhookProcessor,
        resource_config: GithubPullRequestConfig,
    ) -> None:
        resource_config.selector.api = "graphql"
        resource_config.selector.states = ["closed"]

        pr_data = {"id": 1, "number": 101, "title": "Test PR", "state": "closed"}
        repo_data = {"name": "test-repo", "full_name": "test-org/test-repo"}
        payload = {
            "action": "closed",
            "pull_request": pr_data,
            "repository": repo_data,
            "organization": {"login": "test-org"},
        }
        fetched_pr = {**pr_data, "state": "merged", "additional_data": "from_api"}
        mock_exporter = AsyncMock()
        mock_exporter.get_resource.return_value = fetched_pr

        with patch(
            "github.core.exporters.pull_request_exporter.fetch.GraphQLPullRequestExporter",
            return_value=mock_exporter,
        ):
            result = await pull_request_webhook_processor.handle_event(
                payload, resource_config
            )

        assert result.updated_raw_results == [fetched_pr]
        assert result.deleted_raw_results == []

    async def test_handle_event_attaches_comments_on_pull_request_webhook(
        self,
        pull_request_webhook_processor: PullRequestWebhookProcessor,
        resource_config: GithubPullRequestConfig,
    ) -> None:
        resource_config.selector.include_comments = True
        pr_data = {"id": 1, "number": 101, "title": "Test PR", "state": "open"}
        payload = {
            "action": "synchronize",
            "pull_request": pr_data,
            "repository": {"name": "test-repo"},
            "organization": {"login": "test-org"},
        }
        updated_pr_data = {
            **pr_data,
            "__repository": "test-repo",
            "__comments": [{"id": 9, "__commentType": "comment"}],
        }

        with patch(
            "github.webhook.webhook_processors.base_pull_request_webhook_processor.fetch_single_pull_request",
            new=AsyncMock(return_value=updated_pr_data),
        ):
            result = await pull_request_webhook_processor.handle_event(
                payload, resource_config
            )

        assert (
            result.updated_raw_results[0]["__comments"] == updated_pr_data["__comments"]
        )

    async def test_handle_event_refreshes_commits_on_synchronize(
        self,
        pull_request_webhook_processor: PullRequestWebhookProcessor,
        resource_config: GithubPullRequestConfig,
    ) -> None:
        resource_config.selector.include_commits = True
        pr_data = {"id": 1, "number": 101, "title": "Test PR", "state": "open"}
        payload = {
            "action": "synchronize",
            "pull_request": pr_data,
            "repository": {"name": "test-repo", "full_name": "test-org/test-repo"},
            "organization": {"login": "test-org"},
        }
        mock_exporter = AsyncMock()
        mock_exporter.get_resource.return_value = {
            **pr_data,
            "__commits": [{"sha": "aaa"}],
        }

        with patch(
            "github.core.exporters.pull_request_exporter.fetch.RestPullRequestExporter",
            return_value=mock_exporter,
        ):
            result = await pull_request_webhook_processor.handle_event(
                payload, resource_config
            )

        called_opts = mock_exporter.get_resource.call_args.args[0]
        assert called_opts["include_commits"] is True
        assert result.updated_raw_results[0]["__commits"] == [{"sha": "aaa"}]
