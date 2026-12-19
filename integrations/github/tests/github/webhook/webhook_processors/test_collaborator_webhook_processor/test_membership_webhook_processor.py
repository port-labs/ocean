import httpx
from integration import (
    GithubCollaboratorConfig,
    GithubCollaboratorSelector,
    GithubPortAppConfig,
)
from port_ocean.core.handlers.port_app_config.models import (
    EntityMapping,
    MappingsConfig,
    PortResourceConfig,
)
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor import (
    CollaboratorMembershipWebhookProcessor,
)
from github.helpers.utils import ObjectKind
from port_ocean.core.handlers.webhook.webhook_event import (
    WebhookEvent,
    WebhookEventRawResults,
)
from github.core.options import SingleTeamOptions
from typing import Any
from collections.abc import AsyncGenerator
from port_ocean.context.event import event_context

VALID_MEMBERSHIP_COLLABORATOR_PAYLOADS: dict[str, Any] = {
    "action": "added",
    "repository": {"name": "test-repo"},
    "organization": {"login": "test-org"},
    "team": {"name": "test-team", "slug": "test-team"},
    "member": {"login": "test-user", "id": 1},
}

INVALID_MEMBERSHIP_COLLABORATOR_PAYLOADS: dict[str, Any] = {
    "invalid": {
        "action": "invalid",
    },
    "missing_org": {
        "action": "added",
        "team": {"name": "test-team", "slug": "test-team"},
        "member": {"login": "test-user"},
    },
    "missing_team": {
        "action": "added",
        "organization": {"login": "test-org"},
        "member": {"login": "test-user"},
    },
    "missing_member": {
        "action": "added",
        "organization": {"login": "test-org"},
        "team": {"name": "test-team", "slug": "test-team"},
    },
    "missing_org_login": {
        "action": "added",
        "organization": {},
        "team": {"name": "test-team", "slug": "test-team"},
        "member": {"login": "test-user"},
    },
    "missing_team_name": {
        "action": "added",
        "organization": {"login": "test-org"},
        "team": {"slug": "test-team"},
        "member": {"login": "test-user"},
    },
    "missing_member_login": {
        "action": "added",
        "organization": {"login": "test-org"},
        "team": {"name": "test-team", "slug": "test-team"},
        "member": {},
    },
}


@pytest.fixture
def resource_config() -> GithubCollaboratorConfig:
    return GithubCollaboratorConfig(
        kind=ObjectKind.COLLABORATOR,
        selector=GithubCollaboratorSelector(query="true", affiliation="all"),
        port=PortResourceConfig(
            entity=MappingsConfig(
                mappings=EntityMapping(
                    identifier=".login",
                    title=".login",
                    blueprint='"githubCollaborator"',
                    properties={},
                )
            )
        ),
    )


@pytest.fixture
def membership_webhook_processor(
    mock_webhook_event: WebhookEvent,
) -> CollaboratorMembershipWebhookProcessor:
    return CollaboratorMembershipWebhookProcessor(event=mock_webhook_event)


@pytest.mark.asyncio
class TestCollaboratorMembershipWebhookProcessor:
    @pytest.mark.parametrize(
        "event_type,action,expected",
        [
            ("membership", "added", True),
            ("membership", "edited", True),
            ("membership", "removed", True),
            ("member", "added", False),
            ("membership", "unknown_action", False),
            ("membership", None, False),
        ],
    )
    async def test_should_process_event(
        self,
        membership_webhook_processor: CollaboratorMembershipWebhookProcessor,
        event_type: str,
        action: str,
        expected: bool,
    ) -> None:
        mock_event = MagicMock(spec=WebhookEvent)
        mock_event.headers = {"x-github-event": event_type}
        mock_event.payload = {"action": action}

        assert (
            await membership_webhook_processor._should_process_event(mock_event)
            is expected
        )

    async def test_get_matching_kinds(
        self, membership_webhook_processor: CollaboratorMembershipWebhookProcessor
    ) -> None:
        mock_event = MagicMock(spec=WebhookEvent)

        assert await membership_webhook_processor.get_matching_kinds(mock_event) == [
            ObjectKind.COLLABORATOR
        ]

    @pytest.mark.parametrize(
        "payload,expected_result",
        [
            (VALID_MEMBERSHIP_COLLABORATOR_PAYLOADS, True),
            (INVALID_MEMBERSHIP_COLLABORATOR_PAYLOADS["invalid"], False),
            (INVALID_MEMBERSHIP_COLLABORATOR_PAYLOADS["missing_org"], False),
            (INVALID_MEMBERSHIP_COLLABORATOR_PAYLOADS["missing_team"], False),
            (INVALID_MEMBERSHIP_COLLABORATOR_PAYLOADS["missing_member"], False),
            (INVALID_MEMBERSHIP_COLLABORATOR_PAYLOADS["missing_org_login"], False),
            (INVALID_MEMBERSHIP_COLLABORATOR_PAYLOADS["missing_team_name"], False),
            (INVALID_MEMBERSHIP_COLLABORATOR_PAYLOADS["missing_member_login"], False),
        ],
    )
    async def test_validate_payload(
        self,
        membership_webhook_processor: CollaboratorMembershipWebhookProcessor,
        payload: dict[str, Any],
        expected_result: bool,
        mock_port_app_config: GithubPortAppConfig,
    ) -> None:
        mock_port_app_config.repository_type = "all"

        async with event_context("test_event") as event_context_obj:
            event_context_obj.port_app_config = mock_port_app_config
            assert (
                await membership_webhook_processor.validate_payload(payload)
                is expected_result
            )

    @pytest.mark.parametrize("action", ["added", "edited"])
    async def test_handle_event_upsert(
        self,
        membership_webhook_processor: CollaboratorMembershipWebhookProcessor,
        resource_config: GithubCollaboratorConfig,
        mock_port_app_config: GithubPortAppConfig,
        action: str,
    ) -> None:
        payload = VALID_MEMBERSHIP_COLLABORATOR_PAYLOADS.copy()
        payload["action"] = action

        mock_repositories = [
            {"name": "repo1", "full_name": "org/repo1", "visibility": "public"},
            {"name": "repo2", "full_name": "org/repo2", "visibility": "public"},
        ]

        with patch(
            "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.create_github_client_for_org"
        ) as mock_create_client:
            mock_client = MagicMock()
            mock_create_client.return_value = mock_client

            with patch(
                "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.RestTeamExporter"
            ) as mock_team_exporter_class:
                mock_team_exporter = MagicMock()
                mock_team_exporter_class.return_value = mock_team_exporter

                async def mock_get_team_repositories() -> (
                    AsyncGenerator[list[dict[str, Any]], None]
                ):
                    yield mock_repositories

                mock_team_exporter.get_team_repositories_by_slug.return_value = (
                    mock_get_team_repositories()
                )

                async with event_context("test_event") as event_context_obj:
                    event_context_obj.port_app_config = mock_port_app_config
                    result = await membership_webhook_processor.handle_event(
                        payload, resource_config
                    )

                assert isinstance(result, WebhookEventRawResults)
                assert len(result.updated_raw_results) == len(mock_repositories)
                for i, repo in enumerate(mock_repositories):
                    assert result.updated_raw_results[i]["__repository"] == repo["name"]
                    assert result.updated_raw_results[i]["login"] == "test-user"
                assert result.deleted_raw_results == []

                mock_team_exporter.get_team_repositories_by_slug.assert_called_once_with(
                    SingleTeamOptions(organization="test-org", slug="test-team")
                )

    @pytest.mark.parametrize("action", ["removed", "deleted"])
    async def test_handle_event_reconcile(
        self,
        membership_webhook_processor: CollaboratorMembershipWebhookProcessor,
        resource_config: GithubCollaboratorConfig,
        mock_port_app_config: GithubPortAppConfig,
        action: str,
    ) -> None:
        payload = VALID_MEMBERSHIP_COLLABORATOR_PAYLOADS.copy()
        payload["action"] = action

        mock_repositories = [
            {"name": "repo1", "full_name": "org/repo1", "visibility": "public"},
            {"name": "repo2", "full_name": "org/repo2", "visibility": "public"},
        ]

        still_collaborator_data = {
            "login": "test-user",
            "id": 1,
            "__repository": "repo1",
            "__organization": "test-org",
        }

        with patch(
            "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.create_github_client_for_org"
        ) as mock_create_client:
            mock_client = MagicMock()
            mock_create_client.return_value = mock_client

            with patch(
                "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.RestTeamExporter"
            ) as mock_team_exporter_class:
                mock_team_exporter = MagicMock()
                mock_team_exporter_class.return_value = mock_team_exporter

                async def mock_get_team_repositories() -> (
                    AsyncGenerator[list[dict[str, Any]], None]
                ):
                    yield mock_repositories

                mock_team_exporter.get_team_repositories_by_slug.return_value = (
                    mock_get_team_repositories()
                )

                with patch(
                    "github.webhook.webhook_processors.collaborator_webhook_processor.utils.RestCollaboratorExporter"
                ) as mock_collab_exporter_class:
                    mock_collab_exporter = MagicMock()
                    mock_collab_exporter_class.return_value = mock_collab_exporter

                    async def mock_get_resource(
                        options: Any,
                    ) -> dict[str, Any] | None:
                        if options["repo_name"] == "repo1":
                            return still_collaborator_data
                        return None

                    mock_collab_exporter.get_resource = AsyncMock(
                        side_effect=mock_get_resource
                    )

                    async with event_context("test_event") as event_context_obj:
                        event_context_obj.port_app_config = mock_port_app_config
                        result = await membership_webhook_processor.handle_event(
                            payload, resource_config
                        )

                assert isinstance(result, WebhookEventRawResults)
                assert len(result.updated_raw_results) == 1
                assert result.updated_raw_results[0] == still_collaborator_data
                assert len(result.deleted_raw_results) == 1
                assert result.deleted_raw_results[0]["login"] == "test-user"
                assert result.deleted_raw_results[0]["id"] == 1
                assert result.deleted_raw_results[0]["__repository"] == "repo2"
                assert result.deleted_raw_results[0]["__organization"] == "test-org"

    async def test_handle_event_reconcile_skips_repo_on_api_error(
        self,
        membership_webhook_processor: CollaboratorMembershipWebhookProcessor,
        resource_config: GithubCollaboratorConfig,
        mock_port_app_config: GithubPortAppConfig,
    ) -> None:
        payload = VALID_MEMBERSHIP_COLLABORATOR_PAYLOADS.copy()
        payload["action"] = "removed"

        mock_repositories = [
            {"name": "repo1", "full_name": "org/repo1", "visibility": "public"},
            {"name": "repo2", "full_name": "org/repo2", "visibility": "public"},
        ]

        still_collaborator_data = {
            "login": "test-user",
            "id": 1,
            "__repository": "repo2",
            "__organization": "test-org",
        }

        with patch(
            "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.create_github_client_for_org"
        ) as mock_create_client:
            mock_client = MagicMock()
            mock_create_client.return_value = mock_client

            with patch(
                "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.RestTeamExporter"
            ) as mock_team_exporter_class:
                mock_team_exporter = MagicMock()
                mock_team_exporter_class.return_value = mock_team_exporter

                async def mock_get_team_repositories() -> (
                    AsyncGenerator[list[dict[str, Any]], None]
                ):
                    yield mock_repositories

                mock_team_exporter.get_team_repositories_by_slug.return_value = (
                    mock_get_team_repositories()
                )

                with patch(
                    "github.webhook.webhook_processors.collaborator_webhook_processor.utils.RestCollaboratorExporter"
                ) as mock_collab_exporter_class:
                    mock_collab_exporter = MagicMock()
                    mock_collab_exporter_class.return_value = mock_collab_exporter

                    async def mock_get_resource(
                        options: Any,
                    ) -> dict[str, Any] | None:
                        if options["repo_name"] == "repo1":
                            raise httpx.HTTPStatusError(
                                "Server Error",
                                request=httpx.Request("GET", "https://api.github.com"),
                                response=httpx.Response(500),
                            )
                        return still_collaborator_data

                    mock_collab_exporter.get_resource = AsyncMock(
                        side_effect=mock_get_resource
                    )

                    async with event_context("test_event") as event_context_obj:
                        event_context_obj.port_app_config = mock_port_app_config
                        result = await membership_webhook_processor.handle_event(
                            payload, resource_config
                        )

                assert isinstance(result, WebhookEventRawResults)
                assert len(result.updated_raw_results) == 1
                assert result.updated_raw_results[0] == still_collaborator_data
                assert result.deleted_raw_results == []

    async def test_handle_event_reconcile_skips_repo_on_network_error(
        self,
        membership_webhook_processor: CollaboratorMembershipWebhookProcessor,
        resource_config: GithubCollaboratorConfig,
        mock_port_app_config: GithubPortAppConfig,
    ) -> None:
        payload = VALID_MEMBERSHIP_COLLABORATOR_PAYLOADS.copy()
        payload["action"] = "removed"

        mock_repositories = [
            {"name": "repo1", "full_name": "org/repo1", "visibility": "public"},
            {"name": "repo2", "full_name": "org/repo2", "visibility": "public"},
        ]

        still_collaborator_data = {
            "login": "test-user",
            "id": 1,
            "__repository": "repo2",
            "__organization": "test-org",
        }

        with patch(
            "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.create_github_client_for_org"
        ) as mock_create_client:
            mock_client = MagicMock()
            mock_create_client.return_value = mock_client

            with patch(
                "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.RestTeamExporter"
            ) as mock_team_exporter_class:
                mock_team_exporter = MagicMock()
                mock_team_exporter_class.return_value = mock_team_exporter

                async def mock_get_team_repositories() -> (
                    AsyncGenerator[list[dict[str, Any]], None]
                ):
                    yield mock_repositories

                mock_team_exporter.get_team_repositories_by_slug.return_value = (
                    mock_get_team_repositories()
                )

                with patch(
                    "github.webhook.webhook_processors.collaborator_webhook_processor.utils.RestCollaboratorExporter"
                ) as mock_collab_exporter_class:
                    mock_collab_exporter = MagicMock()
                    mock_collab_exporter_class.return_value = mock_collab_exporter

                    async def mock_get_resource(
                        options: Any,
                    ) -> dict[str, Any] | None:
                        if options["repo_name"] == "repo1":
                            raise httpx.ConnectTimeout("Connection timed out")
                        return still_collaborator_data

                    mock_collab_exporter.get_resource = AsyncMock(
                        side_effect=mock_get_resource
                    )

                    async with event_context("test_event") as event_context_obj:
                        event_context_obj.port_app_config = mock_port_app_config
                        result = await membership_webhook_processor.handle_event(
                            payload, resource_config
                        )

                assert isinstance(result, WebhookEventRawResults)
                assert len(result.updated_raw_results) == 1
                assert result.updated_raw_results[0] == still_collaborator_data
                assert result.deleted_raw_results == []

    async def test_handle_event_skips_when_affiliation_filter_enabled(
        self,
        membership_webhook_processor: CollaboratorMembershipWebhookProcessor,
        resource_config: GithubCollaboratorConfig,
        mock_port_app_config: GithubPortAppConfig,
    ) -> None:
        payload = VALID_MEMBERSHIP_COLLABORATOR_PAYLOADS.copy()
        payload["action"] = "added"

        # Enable affiliation filtering -> skip collaborator live events
        resource_config.selector.affiliation = "outside"

        with patch(
            "github.webhook.webhook_processors.collaborator_webhook_processor.membership_webhook_processor.create_github_client_for_org"
        ) as mock_create_client:
            async with event_context("test_event") as event_context_obj:
                event_context_obj.port_app_config = mock_port_app_config
                result = await membership_webhook_processor.handle_event(
                    payload, resource_config
                )

            assert isinstance(result, WebhookEventRawResults)
            assert result.updated_raw_results == []
            assert result.deleted_raw_results == []
            mock_create_client.assert_not_called()

    async def test_enrich_collaborators_with_repositories(
        self, membership_webhook_processor: CollaboratorMembershipWebhookProcessor
    ) -> None:
        """Test the helper method that enriches collaborators with repository information."""
        member_data = {"login": "test-user", "name": "Test User"}
        repositories = [
            {"name": "repo1", "full_name": "org/repo1"},
            {"name": "repo2", "full_name": "org/repo2"},
        ]

        result = membership_webhook_processor._enrich_collaborators_with_repositories(
            member_data, repositories, "test-org"
        )

        assert len(result) == 2
        assert result[0]["login"] == "test-user"
        assert result[0]["__repository"] == "repo1"
        assert result[1]["login"] == "test-user"
        assert result[1]["__repository"] == "repo2"
        assert all(item["__organization"] == "test-org" for item in result)
