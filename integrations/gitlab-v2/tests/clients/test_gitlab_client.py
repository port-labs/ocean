import asyncio
from datetime import datetime, timezone
from typing import Any, AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, call, patch

import httpx
import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.helpers.utils import build_search_query, is_bot_member


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    """Initialize mock Ocean context for all tests"""
    try:
        mock_app = MagicMock()
        mock_app.config.integration.config = {
            "gitlab_host": "https://gitlab.example.com",
            "gitlab_token": "test-token",
        }
        mock_app.cache_provider = AsyncMock()
        mock_app.cache_provider.get.return_value = None
        initialize_port_ocean_context(mock_app)
    except PortOceanContextAlreadyInitializedError:
        pass


# Simple async generator function for mocking
async def async_mock_generator(items: list[Any]) -> AsyncGenerator[Any, None]:
    for item in items:
        yield item


async def async_raising_generator(error: Exception) -> AsyncGenerator[Any, None]:
    raise error
    yield  # pragma: no cover


_MISSING = object()


@pytest.mark.asyncio
class TestGitLabClient:
    @pytest.fixture
    def client(self) -> GitLabClient:
        """Initialize GitLab client with test configuration"""
        return GitLabClient("https://gitlab.example.com", "test-token")

    async def test_get_projects(self, client: GitLabClient) -> None:
        """Test project fetching and enrichment with languages and labels via REST."""
        # Arrange
        mock_projects = [
            {
                "id": "1",
                "name": "Test Project",
                "path_with_namespace": "test/test-project",
            }
        ]
        mock_languages = {"Python": 50.0, "JavaScript": 30.0}

        with (
            patch.object(client.rest, "get_paginated_resource") as mock_get_resource,
            patch.object(
                client.rest,
                "get_project_languages",
                AsyncMock(return_value=mock_languages),
            ) as mock_get_languages,
        ):

            # Mock get_resource to yield projects
            mock_get_resource.return_value = async_mock_generator([mock_projects])

            # Act
            results = []
            params = {"some": "param"}
            async for batch in client.get_projects(
                params=params,
                max_concurrent=1,
                include_languages=True,
            ):
                results.extend(batch)

            # Assert
            assert len(results) == 1  # One project in the batch
            assert results[0]["name"] == "Test Project"
            assert results[0]["__languages"] == mock_languages
            mock_get_languages.assert_called_once_with("test/test-project")

    async def test_get_projects_with_project_query_config(
        self, client: GitLabClient
    ) -> None:
        """Test project fetching and enrichment with languages and labels via REST."""
        # Arrange
        mock_projects = [
            {
                "id": "1",
                "name": "Test Project",
                "path_with_namespace": "test/test-project",
            }
        ]
        mock_languages = {"Python": 50.0, "JavaScript": 30.0}

        with (
            patch.object(client.rest, "get_paginated_resource") as mock_get_resource,
            patch.object(
                client.rest,
                "get_project_languages",
                AsyncMock(return_value=mock_languages),
            ) as mock_get_languages,
        ):

            # Mock get_resource to yield projects
            mock_get_resource.return_value = async_mock_generator([mock_projects])

            # Act
            results = []
            params = {"some": "param", "search": "test"}
            async for batch in client.get_projects(
                params=params,
                max_concurrent=1,
                include_languages=True,
            ):
                results.extend(batch)

            # Assert
            assert len(results) == 1  # One project in the batch
            assert results[0]["name"] == "Test Project"
            assert results[0]["__languages"] == mock_languages
            mock_get_resource.assert_called_once_with(
                "projects",
                params={"all_available": True, "some": "param", "search": "test"},
            )
            mock_get_languages.assert_called_once_with("test/test-project")

    async def test_get_groups(self, client: GitLabClient) -> None:
        """Test group fetching with default config behavior (use_min_access_level=True, min_access_level=30)"""

        # Arrange
        mock_groups: list[dict[str, Any]] = [{"id": 1, "name": "Test Group"}]

        # Use a context manager for patching
        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_groups]),
        ) as mock_get_resource:
            # Act - Test default config behavior (like main.py would call)
            results: list[dict[str, Any]] = []
            async for batch in client.get_groups(params={"min_access_level": 30}):
                results.extend(batch)

            # Assert
            assert len(results) == 1
            assert results[0]["name"] == "Test Group"
            mock_get_resource.assert_called_once_with(
                "groups",
                params={
                    "min_access_level": 30,
                    "all_available": True,
                },
            )

    async def test_get_groups_with_group_query_config(
        self, client: GitLabClient
    ) -> None:
        """Test group fetching with group query config"""

        # Arrange
        mock_groups: list[dict[str, Any]] = [{"id": 1, "name": "Test Group"}]

        # Use a context manager for patching
        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_groups]),
        ) as mock_get_resource:
            # Act - Test default config behavior (like main.py would call)
            results: list[dict[str, Any]] = []
            async for batch in client.get_groups(
                params={"min_access_level": 30, "search": "test"}
            ):
                results.extend(batch)

            # Assert
            assert len(results) == 1
            assert results[0]["name"] == "Test Group"
            mock_get_resource.assert_called_once_with(
                "groups",
                params={
                    "min_access_level": 30,
                    "all_available": True,
                    "search": "test",
                },
            )

    async def test_get_groups_owned(self, client: GitLabClient) -> None:
        """Test group fetching with specific access level (use_min_access_level=True, min_access_level=50)"""

        # Arrange
        mock_groups: list[dict[str, Any]] = [
            {"id": 1, "name": "Test Group"},
        ]

        # Use a context manager for patching
        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_groups]),
        ) as mock_get_resource:
            # Act
            results: list[dict[str, Any]] = []
            async for batch in client.get_groups(params={"min_access_level": 50}):
                results.extend(batch)

            # Assert
            assert len(results) == 1
            assert results[0]["name"] == "Test Group"
            mock_get_resource.assert_called_once_with(
                "groups",
                params={
                    "min_access_level": 50,
                    "all_available": True,
                },
            )

    async def test_get_personal_namespace_projects(self, client: GitLabClient) -> None:
        mock_projects = [
            {"id": 1, "namespace": {"kind": "user"}},
            {"id": 2, "namespace": {"kind": "group"}},
            {"id": 3, "namespace": {"kind": "user"}},
        ]

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_projects]),
        ) as mock_get_resource:
            results: list[dict[str, Any]] = []
            async for batch in client.get_personal_namespace_projects():
                results.extend(batch)

            assert len(results) == 2
            assert results[0]["id"] == 1
            assert results[1]["id"] == 3
            mock_get_resource.assert_called_once_with(
                "projects",
                params={
                    "owned": True,
                    "all_available": True,
                },
            )

    async def test_get_groups_use_min_access_level(self, client: GitLabClient) -> None:
        """Test group fetching with use_min_access_level=False (no min_access_level filtering)"""
        # Arrange
        mock_groups: list[dict[str, Any]] = [
            {"id": 1, "name": "Test Group"},
        ]

        # Use a context manager for patching
        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_groups]),
        ) as mock_get_resource:
            # Act
            results: list[dict[str, Any]] = []
            async for batch in client.get_groups(params={}):
                results.extend(batch)

            # Assert
            assert len(results) == 1
            assert results[0]["name"] == "Test Group"
            mock_get_resource.assert_called_once_with(
                "groups",
                params={
                    "all_available": True,
                },
            )

    async def test_get_group_resource(self, client: GitLabClient) -> None:
        """Test group resource fetching delegates to REST client"""
        # Arrange
        mock_issues: list[dict[str, Any]] = [{"id": 1, "title": "Test Issue"}]
        group: list[dict[str, Any]] = [{"id": "123"}]

        # Use a context manager for patching
        with patch.object(
            client.rest,
            "get_paginated_group_resource",
            return_value=async_mock_generator([mock_issues]),
        ) as mock_get_group_resource:
            # Act
            results: list[dict[str, Any]] = []
            async for batch in client.get_groups_resource(
                group, "issues"
            ):  # Changed to pass list of groups
                results.extend(batch)

            # Assert
            assert len(results) == 1
            assert results[0]["title"] == "Test Issue"
            mock_get_group_resource.assert_called_once_with("123", "issues", None)

    async def test_get_group(self, client: GitLabClient) -> None:
        """Test fetching a single group by ID"""
        # Arrange
        group_id = 456
        mock_group = {
            "id": group_id,
            "name": "Test Group",
            "path": "test-group",
        }

        with patch.object(
            client.rest, "send_api_request", AsyncMock(return_value=mock_group)
        ) as mock_send_request:
            # Act
            result = await client.get_group(group_id)

            # Assert
            assert result == mock_group
            mock_send_request.assert_called_once_with("GET", f"groups/{group_id}")

    async def test_get_merge_request(self, client: GitLabClient) -> None:
        """Test fetching a single merge request by ID"""
        # Arrange
        project_id = 123
        merge_request_id = 789
        mock_merge_request = {
            "id": merge_request_id,
            "title": "Test Merge Request",
            "state": "opened",
        }

        with patch.object(
            client.rest, "send_api_request", AsyncMock(return_value=mock_merge_request)
        ) as mock_send_request:
            # Act
            result = await client.get_merge_request(project_id, merge_request_id)

            # Assert
            assert result == mock_merge_request
            mock_send_request.assert_called_once_with(
                "GET", f"projects/{project_id}/merge_requests/{merge_request_id}"
            )

    async def test_update_merge_request(self, client: GitLabClient) -> None:
        project_path = "my-group/my-project"
        merge_request_iid = 18
        payload = {"title": "New title", "assignee_ids": [1, 2]}
        mock_merge_request = {
            "iid": merge_request_iid,
            "web_url": "https://gitlab.example.com/my-group/my-project/-/merge_requests/18",
        }

        with patch.object(
            client.rest, "send_api_request", AsyncMock(return_value=mock_merge_request)
        ) as mock_send_request:
            result = await client.update_merge_request(
                project_path, merge_request_iid, payload
            )

            assert result == mock_merge_request
            mock_send_request.assert_called_once_with(
                "PUT",
                "projects/my-group%2Fmy-project/merge_requests/18",
                data=payload,
            )

    async def test_get_issue(self, client: GitLabClient) -> None:
        """Test fetching a single issue by ID"""
        # Arrange
        project_id = 123
        issue_id = 101
        mock_issue = {
            "id": issue_id,
            "title": "Test Issue",
            "state": "opened",
        }

        with patch.object(
            client.rest, "send_api_request", AsyncMock(return_value=mock_issue)
        ) as mock_send_request:
            # Act
            result = await client.get_issue(project_id, issue_id)

            # Assert
            assert result == mock_issue
            mock_send_request.assert_called_once_with(
                "GET", f"projects/{project_id}/issues/{issue_id}"
            )

    async def test_get_group_member(self, client: GitLabClient) -> None:
        """Test fetching a single group member by ID"""
        # Arrange
        group_id = 456
        member_id = 202
        mock_member = {
            "id": member_id,
            "username": "testuser",
            "name": "Test User",
        }

        with patch.object(
            client.rest, "send_api_request", AsyncMock(return_value=mock_member)
        ) as mock_send_request:
            # Act
            result = await client.get_group_member(group_id, member_id)

            # Assert
            assert result == mock_member
            mock_send_request.assert_called_once_with(
                "GET", f"groups/{group_id}/members/{member_id}"
            )

    async def test_get_group_members(self, client: GitLabClient) -> None:
        """Test fetching group members with and without bot filtering"""
        # Arrange
        group_id = "456"
        mock_members = [
            {"id": 1, "username": "user1", "name": "User One", "bot": False},
            {"id": 2, "username": "bot1", "name": "Bot One", "bot": True},
            {"id": 3, "username": "user2", "name": "User Two", "bot": False},
        ]

        with patch.object(
            client.rest,
            "get_paginated_group_resource",
            return_value=async_mock_generator([mock_members]),
        ) as mock_get_resource:
            # Act - with bot members
            results_with_bots = []
            async for batch in client.get_group_members(
                group_id, include_bot_members=True, include_inherited_members=False
            ):
                results_with_bots.extend(batch)

            # Assert - with bot members
            assert len(results_with_bots) == 3
            assert results_with_bots[0]["username"] == "user1"
            assert results_with_bots[1]["username"] == "bot1"
            assert results_with_bots[2]["username"] == "user2"
            mock_get_resource.assert_called_with(group_id, "members")

            # Reset mock and set up for the second test case
            mock_get_resource.reset_mock()
            mock_get_resource.return_value = async_mock_generator([mock_members])

            # Act - without bot members
            results_without_bots = []
            async for batch in client.get_group_members(
                group_id, include_bot_members=False, include_inherited_members=False
            ):
                results_without_bots.extend(batch)

            # Assert - without bot members
            assert len(results_without_bots) == 2
            assert results_without_bots[0]["username"] == "user1"
            assert results_without_bots[1]["username"] == "user2"
            mock_get_resource.assert_called_with(group_id, "members")

    async def test_get_group_members_with_inherited_members(
        self, client: GitLabClient
    ) -> None:
        """Test fetching group members with inherited members"""
        # Arrange
        group_id = "456"
        mock_members = [
            {"id": 1, "username": "user1", "name": "User One", "bot": False},
            {"id": 2, "username": "bot1", "name": "Bot One", "bot": True},
            {"id": 3, "username": "user2", "name": "User Two", "bot": False},
        ]

        with patch.object(
            client.rest,
            "get_paginated_group_resource",
            return_value=async_mock_generator([mock_members]),
        ) as mock_get_resource:
            # Act
            results = []
            async for batch in client.get_group_members(
                group_id, include_bot_members=True, include_inherited_members=True
            ):
                results.extend(batch)

            # Assert
            assert len(results) == 3
            assert results[0]["username"] == "user1"
            assert results[1]["username"] == "bot1"
            assert results[2]["username"] == "user2"
            mock_get_resource.assert_called_with(group_id, "members/all")

    async def test_enrich_group_with_members(self, client: GitLabClient) -> None:
        """Test enriching a group with its members"""
        # Arrange
        group = {"id": "456", "name": "Test Group"}
        mock_members = [
            {
                "id": 1,
                "username": "user1",
                "name": "User One",
                "email": "user1@example.com",
                "access_level": 10,
            },
            {"id": 2, "username": "user2", "name": "User Two", "access_level": 10},
        ]

        with patch.object(
            client,
            "get_group_members",
            return_value=async_mock_generator([mock_members]),
        ) as mock_get_members:
            # Act
            result = await client.enrich_group_with_members(
                group, include_bot_members=True, include_inherited_members=False
            )

            # Assert
            assert result["id"] == "456"
            assert result["name"] == "Test Group"
            assert "__members" in result
            assert len(result["__members"]) == 2
            assert result["__members"][0]["username"] == "user1"
            assert result["__members"][1]["username"] == "user2"
            assert result["__members"][0]["email"] == "user1@example.com"
            assert result["__members"][1]["email"] is None
            mock_get_members.assert_called_once_with("456", True, False)

    async def test_enrich_group_with_members_inherited(
        self, client: GitLabClient
    ) -> None:
        """Test that enrich_group_with_members passes include_inherited_members=True down"""
        group = {"id": "456", "name": "Test Group"}
        mock_members = [
            {
                "id": 1,
                "username": "user1",
                "name": "User One",
                "email": "user1@example.com",
                "access_level": 10,
            },
            {
                "id": 2,
                "username": "inherited_user",
                "name": "Inherited User",
                "access_level": 10,
            },
        ]

        with patch.object(
            client,
            "get_group_members",
            return_value=async_mock_generator([mock_members]),
        ) as mock_get_members:
            result = await client.enrich_group_with_members(
                group, include_bot_members=False, include_inherited_members=True
            )

            assert "__members" in result
            assert len(result["__members"]) == 2
            assert result["__members"][1]["username"] == "inherited_user"
            mock_get_members.assert_called_once_with("456", False, True)

    async def test_get_project_members(self, client: GitLabClient) -> None:
        """Test fetching project members with and without bot filtering"""
        project_id = "789"
        mock_members = [
            {"id": 1, "username": "user1", "name": "User One", "bot": False},
            {"id": 2, "username": "bot1", "name": "Bot One", "bot": True},
            {"id": 3, "username": "user2", "name": "User Two", "bot": False},
        ]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([mock_members]),
        ) as mock_get_resource:
            results_with_bots = []
            async for batch in client.get_project_members(
                project_id, include_bot_members=True, include_inherited_members=False
            ):
                results_with_bots.extend(batch)

            assert len(results_with_bots) == 3
            mock_get_resource.assert_called_with(project_id, "members")

            mock_get_resource.reset_mock()
            mock_get_resource.return_value = async_mock_generator([mock_members])

            results_without_bots = []
            async for batch in client.get_project_members(
                project_id, include_bot_members=False, include_inherited_members=False
            ):
                results_without_bots.extend(batch)

            assert len(results_without_bots) == 2
            assert all(not m["bot"] for m in results_without_bots)
            mock_get_resource.assert_called_with(project_id, "members")

    async def test_get_project_members_with_inherited(
        self, client: GitLabClient
    ) -> None:
        """Test fetching project members with inherited members uses members/all"""
        project_id = "789"
        mock_members = [
            {"id": 1, "username": "user1", "name": "User One"},
        ]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([mock_members]),
        ) as mock_get_resource:
            results = []
            async for batch in client.get_project_members(
                project_id, include_bot_members=True, include_inherited_members=True
            ):
                results.extend(batch)

            assert len(results) == 1
            mock_get_resource.assert_called_with(project_id, "members/all")

    async def test_enrich_project_with_members(self, client: GitLabClient) -> None:
        """Test enriching a project with its members"""
        project = {"id": "789", "name": "Test Project"}
        mock_members = [
            {
                "id": 1,
                "username": "user1",
                "name": "User One",
                "email": "user1@example.com",
                "access_level": 30,
            },
            {"id": 2, "username": "user2", "name": "User Two", "access_level": 20},
        ]

        with patch.object(
            client,
            "get_project_members",
            return_value=async_mock_generator([mock_members]),
        ) as mock_get_members:
            result = await client.enrich_project_with_members(
                project, include_bot_members=True, include_inherited_members=False
            )

            assert result["id"] == "789"
            assert result["name"] == "Test Project"
            assert "__members" in result
            assert len(result["__members"]) == 2
            assert result["__members"][0]["username"] == "user1"
            assert result["__members"][1]["username"] == "user2"
            assert result["__members"][0]["email"] == "user1@example.com"
            assert result["__members"][1]["email"] is None
            mock_get_members.assert_called_once_with("789", True, False)

    async def test_enrich_project_with_members_inherited(
        self, client: GitLabClient
    ) -> None:
        """Test that enrich_project_with_members passes include_inherited_members=True down"""
        project = {"id": "789", "name": "Test Project"}
        mock_members = [
            {
                "id": 1,
                "username": "user1",
                "name": "User One",
                "email": "user1@example.com",
                "access_level": 30,
            },
            {
                "id": 2,
                "username": "inherited_user",
                "name": "Inherited User",
                "access_level": 10,
            },
        ]

        with patch.object(
            client,
            "get_project_members",
            return_value=async_mock_generator([mock_members]),
        ) as mock_get_members:
            result = await client.enrich_project_with_members(
                project, include_bot_members=False, include_inherited_members=True
            )

            assert "__members" in result
            assert len(result["__members"]) == 2
            assert result["__members"][1]["username"] == "inherited_user"
            mock_get_members.assert_called_once_with("789", False, True)

    async def test_enrich_project_with_members_skips_malformed_rows(
        self, client: GitLabClient
    ) -> None:
        """Incomplete API rows are skipped so one bad member does not fail enrichment."""
        project = {"id": "789", "name": "Test Project"}
        mock_members = [
            {
                "id": 1,
                "username": "user1",
                "name": "User One",
                "access_level": 30,
            },
            {"id": 2, "username": "pending-invite"},
        ]

        with patch.object(
            client,
            "get_project_members",
            return_value=async_mock_generator([mock_members]),
        ):
            result = await client.enrich_project_with_members(
                project, include_bot_members=True, include_inherited_members=False
            )

            assert len(result["__members"]) == 1
            assert result["__members"][0]["username"] == "user1"

    async def test_enrich_group_with_members_skips_malformed_rows(
        self, client: GitLabClient
    ) -> None:
        """Incomplete API rows are skipped for group member enrichment."""
        group = {"id": "456", "name": "Test Group"}
        mock_members = [
            {
                "id": 1,
                "username": "user1",
                "name": "User One",
                "access_level": 10,
            },
            {"username": "broken"},
        ]

        with patch.object(
            client,
            "get_group_members",
            return_value=async_mock_generator([mock_members]),
        ):
            result = await client.enrich_group_with_members(
                group, include_bot_members=True, include_inherited_members=False
            )

            assert len(result["__members"]) == 1
            assert result["__members"][0]["username"] == "user1"

    async def test_enrich_batch(self, client: GitLabClient) -> None:
        """Test the _enrich_batch method"""
        # Arrange
        batch = [
            {"id": 1, "name": "Project 1"},
            {"id": 2, "name": "Project 2"},
        ]

        async def mock_enrich_func(project: dict[str, Any]) -> dict[str, Any]:
            project["enriched"] = True
            return project

        # Act
        result = await client._enrich_batch(batch, mock_enrich_func, max_concurrent=1)

        # Assert
        assert len(result) == 2
        assert result[0]["enriched"] is True
        assert result[1]["enriched"] is True

    async def test_search_files_in_repos(self, client: GitLabClient) -> None:
        """Test file search in specific repositories using scope and query via _search_files_in_repository"""
        processed_files = [
            {"path": "test.json", "project_id": "123", "content": {"key": "value"}}
        ]
        repos = ["group/project"]
        project = {"id": 1, "path_with_namespace": "group/project"}
        scope = "blobs"
        query = build_search_query("test.json")
        with patch.object(
            client,
            "_search_files_in_repository",
            return_value=async_mock_generator([processed_files]),
        ) as mock_search_repo:
            with (
                patch.object(client, "get_project", return_value=project),
                patch.object(
                    client, "get_file_content", return_value='{"key": "value"}'
                ),
            ):
                results = []
                async for batch in client.search_files(
                    scope, query, repositories=repos, skip_parsing=False
                ):
                    results.extend(batch)
                assert len(results) == 1
                assert results[0]["path"] == "test.json"
                assert results[0]["content"] == {"key": "value"}
                mock_search_repo.assert_called_once_with(
                    project,
                    "blobs",
                    query,
                    False,
                    should_use_tree=True,
                    since=None,
                )

    async def test_search_files_passes_since_to_each_repository(
        self, client: GitLabClient
    ) -> None:
        since = datetime(2026, 10, 18, tzinfo=timezone.utc)
        query = build_search_query("**/*.json")
        changed = [{"path": "a.json", "project_id": "123"}]
        project_a = {"id": 1, "path_with_namespace": "group/a"}
        project_b = {"id": 2, "path_with_namespace": "group/b"}
        with (
            patch.object(
                client,
                "get_project",
                side_effect=lambda path: {"group/a": project_a, "group/b": project_b}[
                    path
                ],
            ),
            patch.object(
                client,
                "_search_files_in_repository",
                side_effect=lambda *args, **kwargs: async_mock_generator([changed]),
            ) as mock_search,
        ):
            results = [
                batch
                async for batch in client.search_files(
                    "blobs",
                    query,
                    repositories=["group/a", "group/b"],
                    strategy="repositoryTree",
                    since=since,
                )
            ]

        assert results == [changed, changed]
        assert mock_search.call_args_list == [
            call(project_a, "blobs", query, False, should_use_tree=True, since=since),
            call(project_b, "blobs", query, False, should_use_tree=True, since=since),
        ]

    async def test_search_files_skips_repository_that_cannot_be_read(
        self, client: GitLabClient
    ) -> None:
        """A listed repo whose project GET comes back empty is skipped, the rest still run."""
        readable = {"id": 1, "path_with_namespace": "group/a"}
        query = build_search_query("**/*.json")
        found = [{"path": "a.json", "project_id": "1"}]
        with (
            patch.object(
                client,
                "get_project",
                side_effect=lambda path: readable if path == "group/a" else {},
            ),
            patch.object(
                client,
                "_search_files_in_repository",
                side_effect=lambda *args, **kwargs: async_mock_generator([found]),
            ) as mock_search,
        ):
            results = [
                batch
                async for batch in client.search_files(
                    "blobs",
                    query,
                    repositories=["group/a", "group/missing"],
                    strategy="repositoryTree",
                )
            ]

        assert results == [found]
        assert mock_search.call_count == 1
        assert mock_search.call_args.args[0] == readable

    async def test_changed_files_search_respects_max_concurrent(
        self, client: GitLabClient
    ) -> None:
        since = datetime(2026, 10, 18, tzinfo=timezone.utc)
        query = build_search_query("**/*.json")
        projects = [
            {"id": i, "path_with_namespace": f"group/p{i}", "default_branch": "main"}
            for i in range(5)
        ]
        running = 0
        peak = 0

        async def _search(*args: Any, **kwargs: Any) -> AsyncGenerator[Any, None]:
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1
            yield [{"path": "a.json"}]

        with (
            patch.object(
                client,
                "get_projects",
                side_effect=lambda *args, **kwargs: async_mock_generator([projects]),
            ),
            patch.object(client, "_search_files_in_repository", side_effect=_search),
        ):
            results = [
                batch
                async for batch in client.search_files_in_projects(
                    "blobs",
                    query,
                    should_use_tree=True,
                    max_concurrent=2,
                    since=since,
                )
            ]

        assert len(results) == 5
        assert peak <= 2

    @pytest.mark.parametrize(
        "status_code,response_text",
        [
            (400, "Bad Request"),
            (404, "Not Found"),
        ],
    )
    async def test_match_files_with_project_search_skips_repo_on_skippable_status(
        self,
        client: GitLabClient,
        status_code: int,
        response_text: str,
    ) -> None:
        """Skippable statuses from project blob search skip that repo instead of aborting."""
        mock_response = MagicMock()
        mock_response.status_code = status_code
        mock_response.text = response_text
        error = httpx.HTTPStatusError(
            f"{status_code} {response_text}",
            request=MagicMock(),
            response=mock_response,
        )

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_raising_generator(error),
        ):
            results = [
                batch
                async for batch in client._match_files_with_project_search(
                    "group/bad-repo", "blobs", build_search_query("compose.y_")
                )
            ]

        assert results == []

    async def test_match_files_with_project_search_reraises_non_skippable_status(
        self, client: GitLabClient
    ) -> None:
        """Non-skippable HTTP errors from project blob search still propagate."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"
        error = httpx.HTTPStatusError(
            "500 Internal Server Error", request=MagicMock(), response=mock_response
        )

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_raising_generator(error),
        ):
            with pytest.raises(httpx.HTTPStatusError):
                async for _ in client._match_files_with_project_search(
                    "group/project", "blobs", build_search_query("*.yml")
                ):
                    pass

    async def test_search_files_in_groups(self, client: GitLabClient) -> None:
        """Test file search across all groups — search_files calls get_parent_groups (which calls get_groups) and params are forwarded"""
        mock_groups = [{"id": "1", "name": "Group1"}]
        processed_files = [
            {"path": "test.yaml", "project_id": "123", "content": {"key": "value"}}
        ]
        scope = "blobs"
        query = build_search_query("test.yaml")

        with patch.object(
            client, "get_groups", return_value=async_mock_generator([mock_groups])
        ) as mock_get_groups:
            with patch.object(
                client,
                "_search_files_in_group",
                return_value=async_mock_generator([processed_files]),
            ) as mock_search_group:
                with patch.object(
                    client, "get_file_content", return_value="key: value"
                ):
                    results = []
                    # Act - Test with config parameters (like main.py would call)
                    async for batch in client.search_files(
                        scope,
                        query,
                        skip_parsing=False,
                        params={"min_access_level": 30},
                        strategy="groupSearch",
                    ):
                        results.extend(batch)

                    assert len(results) == 1
                    assert results[0]["path"] == "test.yaml"
                    assert results[0]["content"] == {"key": "value"}

                    # Assert - Should use config parameters, not internal fallback
                    mock_get_groups.assert_called_once_with(
                        params={"min_access_level": 30}
                    )
                    mock_search_group.assert_called_once_with(
                        "1", "blobs", query, False
                    )

    async def test_search_files_in_group_blobs_scope_unavailable(
        self, client: GitLabClient
    ) -> None:
        """400 on group blob search falls back to project search and caches the group."""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {
            "message": "400 Bad request - Advanced search is not available"
        }
        error = httpx.HTTPStatusError(
            "400 Bad Request", request=MagicMock(), response=mock_response
        )

        with patch.object(
            client.rest,
            "get_paginated_resource",
            side_effect=error,
        ) as mock_group_search:
            with patch.object(
                client,
                "_search_files_in_group_projects",
                return_value=async_mock_generator([]),
            ) as mock_fallback:
                results = []
                async for batch in client._search_files_in_group(
                    "my-group", "blobs", build_search_query("test.json")
                ):
                    results.extend(batch)

                # Second call should skip advanced search entirely.
                async for batch in client._search_files_in_group(
                    "my-group", "blobs", build_search_query("other.json")
                ):
                    results.extend(batch)

        assert results == []
        assert mock_group_search.call_count == 1
        assert mock_fallback.call_count == 2
        assert "my-group" in client._groups_without_advanced_search

    async def test_search_files_in_group_blobs_scope_legacy_message(
        self, client: GitLabClient
    ) -> None:
        """Legacy GitLab message still triggers Advanced Search fallback."""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {
            "message": "Scope 'blobs' is not available for this search"
        }
        error = httpx.HTTPStatusError(
            "400 Bad Request", request=MagicMock(), response=mock_response
        )

        with patch.object(
            client.rest,
            "get_paginated_resource",
            side_effect=error,
        ):
            with patch.object(
                client,
                "_search_files_in_group_projects",
                return_value=async_mock_generator([]),
            ) as mock_fallback:
                results = []
                async for batch in client._search_files_in_group(
                    "legacy-group", "blobs", build_search_query("test.json")
                ):
                    results.extend(batch)

        assert results == []
        assert mock_fallback.call_count == 1
        assert "legacy-group" in client._groups_without_advanced_search

    async def test_search_files_in_group_blob_validation_400_raises(
        self, client: GitLabClient
    ) -> None:
        """Request-specific / unrecognized blob 400s are not treated as capability misses."""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {
            "message": "400 Bad request - Some other error"
        }
        error = httpx.HTTPStatusError(
            "400 Bad Request", request=MagicMock(), response=mock_response
        )

        with patch.object(
            client.rest,
            "get_paginated_resource",
            side_effect=error,
        ):
            with patch.object(
                client,
                "_search_files_in_group_projects",
            ) as mock_fallback:
                with pytest.raises(httpx.HTTPStatusError):
                    async for _ in client._search_files_in_group(
                        "my-group", "blobs", build_search_query("test.json")
                    ):
                        pass
                mock_fallback.assert_not_called()

        assert "my-group" not in client._groups_without_advanced_search

    async def test_search_files_in_group_non_blob_400_raises(
        self, client: GitLabClient
    ) -> None:
        """Non-blob group search 400s are not treated as Advanced Search fallback."""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {
            "message": "400 Bad request - Advanced search is not available"
        }
        error = httpx.HTTPStatusError(
            "400 Bad Request", request=MagicMock(), response=mock_response
        )

        with patch.object(
            client.rest,
            "get_paginated_resource",
            side_effect=error,
        ):
            with pytest.raises(httpx.HTTPStatusError):
                async for _ in client._search_files_in_group(
                    "my-group", "issues", build_search_query("test.json")
                ):
                    pass

    async def test_get_file_content(self, client: GitLabClient) -> None:
        """Test fetching file content via REST"""
        # Arrange
        project_id = "123"
        file_path = "test.txt"
        mock_content = "Hello, World!"
        with patch.object(
            client.rest,
            "get_file_content",
            return_value=mock_content,
        ) as mock_get_file_content:
            # Act
            result = await client.get_file_content(project_id, file_path, "main")

            # Assert
            assert result == mock_content
            mock_get_file_content.assert_called_once_with(project_id, file_path, "main")

    async def test_get_project(self, client: GitLabClient) -> None:
        """Test fetching a single project by path"""
        project_path = "group/project"
        mock_project = {
            "id": "123",
            "path_with_namespace": project_path,
            "default_branch": "main",
        }
        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value=mock_project),
        ) as mock_send_request:
            result = await client.get_project(project_path)
            assert result["id"] == "123"
            assert result["path_with_namespace"] == project_path
            mock_send_request.assert_called_once_with("GET", "projects/group%2Fproject")

    async def test_file_exists(self, client: GitLabClient) -> None:
        """Test checking if a file exists in a project"""
        project_id = "123"
        scope = "blobs"
        query = "test.txt"
        mock_response = [{"path": "test.txt"}]  # Non-empty response means exists
        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value=mock_response),
        ) as mock_send_request:
            exists = await client.file_exists(project_id, scope, query)
            assert exists is True
            mock_send_request.assert_called_once_with(
                "GET",
                "projects/123/search",
                params={"scope": "blobs", "search": "test.txt"},
            )

        # Test non-existent file
        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value=[]),  # Empty response means doesn't exist
        ) as mock_send_request:
            exists = await client.file_exists(project_id, scope, query)
            assert exists is False

    async def test_get_repository_tree(self, client: GitLabClient) -> None:
        """Test fetching repository tree (files and folders) for a project"""
        project = {"path_with_namespace": "group/project"}
        path = "src"
        ref = "main"
        mock_tree = [
            {"type": "tree", "name": "folder1"},
            {"type": "blob", "name": "file.txt"},
            {"type": "tree", "name": "folder2"},
        ]
        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([mock_tree]),
        ) as mock_get_paginated:
            results = []
            async for batch in client.get_repository_tree(project, path, ref):
                results.extend(batch)

            assert len(results) == 3
            assert results[0]["type"] == "tree"
            assert results[0]["name"] == "folder1"
            assert results[1]["type"] == "blob"
            assert results[1]["name"] == "file.txt"
            assert results[2]["type"] == "tree"
            assert results[2]["name"] == "folder2"
            mock_get_paginated.assert_called_once_with(
                "group/project",
                "repository/tree",
                {"ref": "main", "path": "src", "recursive": False},
            )

    async def test_get_repository_folders(self, client: GitLabClient) -> None:
        """Test searching folders in a single repository"""
        # Arrange
        repository = "group/project1"
        path = "src"
        branch = "develop"

        mock_project = {
            "id": "1",
            "path_with_namespace": "group/project1",
            "default_branch": "main",
        }

        mock_tree = [
            {"type": "tree", "name": "folder1", "path": "src/folder1"},
            {"type": "blob", "name": "file.txt", "path": "src/file.txt"},
        ]

        with patch.object(
            client, "get_project", AsyncMock(return_value=mock_project)
        ) as mock_get_project:
            with patch.object(
                client.rest,
                "get_paginated_project_resource",
                return_value=async_mock_generator([mock_tree]),
            ) as mock_get_paginated:
                # Act
                results = []
                async for batch in client.get_repository_folders(
                    path, repository, branch
                ):
                    results.extend(batch)

                # Assert
                assert len(results) == 1  # Only one folder from mock_tree
                assert results[0]["folder"]["name"] == "folder1"
                assert results[0]["repo"] == mock_project
                assert results[0]["__branch"] == "develop"

                mock_get_project.assert_called_once_with("group/project1")
                mock_get_paginated.assert_called_once_with(
                    "group/project1",
                    "repository/tree",
                    {"ref": "develop", "path": "src", "recursive": False},
                )

    @pytest.mark.parametrize(
        "default_branch",
        [
            pytest.param(None, id="null"),
            pytest.param("", id="empty"),
            pytest.param(_MISSING, id="missing"),
        ],
    )
    async def test_get_repository_folders_skips_without_default_branch(
        self, client: GitLabClient, default_branch: Any
    ) -> None:
        """Folder tree search skips empty projects with no usable default branch."""
        mock_project: dict[str, Any] = {
            "id": "1",
            "path_with_namespace": "group/empty",
        }
        if default_branch is not _MISSING:
            mock_project["default_branch"] = default_branch

        with patch.object(client, "get_project", AsyncMock(return_value=mock_project)):
            with patch.object(
                client.rest, "get_paginated_project_resource"
            ) as mock_get_paginated:
                results = []
                async for batch in client.get_repository_folders("src", "group/empty"):
                    results.extend(batch)

                assert results == []
                mock_get_paginated.assert_not_called()

    async def test_match_files_with_repository_tree_scoped_directory(
        self, client: GitLabClient
    ) -> None:
        """A non-wildcard directory pattern scopes the tree listing to that directory
        (non-recursive) and matches items against the full repo-root-relative path."""
        mock_project = {
            "id": "1",
            "path_with_namespace": "group/project",
            "default_branch": "main",
        }
        # GitLab returns full repo-root-relative paths even when `path` scopes the listing.
        mock_tree = [
            {"type": "blob", "name": "app.json", "path": "src/config/app.json"},
            {"type": "blob", "name": "other.json", "path": "src/config/other.json"},
        ]

        with patch.object(client, "get_project", AsyncMock(return_value=mock_project)):
            with patch.object(
                client.rest,
                "get_paginated_project_resource",
                return_value=async_mock_generator([mock_tree]),
            ) as mock_get_paginated:
                results = []
                async for batch in client._match_files_with_repository_tree(
                    "group/project", build_search_query("src/config/app.json")
                ):
                    results.extend(batch)

                assert [f["path"] for f in results] == ["src/config/app.json"]
                assert results[0]["ref"] == "main"
                assert results[0]["project_id"] == "1"
                mock_get_paginated.assert_called_once_with(
                    "group/project",
                    "repository/tree",
                    {"ref": "main", "path": "src/config", "recursive": False},
                )

    async def test_match_files_with_repository_tree_scopes_wildcard_prefix(
        self, client: GitLabClient
    ) -> None:
        """Wildcard patterns recurse under their literal prefix, not the whole repo."""
        mock_project = {
            "id": "1",
            "path_with_namespace": "group/project",
            "default_branch": "main",
        }
        mock_tree = [
            {
                "type": "blob",
                "name": "SKILL.md",
                "path": ".cursor/skills/hello/SKILL.md",
            },
            {
                "type": "blob",
                "name": "readme.md",
                "path": ".cursor/skills/hello/readme.md",
            },
        ]

        with patch.object(client, "get_project", AsyncMock(return_value=mock_project)):
            with patch.object(
                client.rest,
                "get_paginated_project_resource",
                return_value=async_mock_generator([mock_tree]),
            ) as mock_get_paginated:
                results = []
                async for batch in client._match_files_with_repository_tree(
                    "group/project",
                    build_search_query(".cursor/skills/**/SKILL.md"),
                ):
                    results.extend(batch)

                assert [f["path"] for f in results] == [".cursor/skills/hello/SKILL.md"]
                mock_get_paginated.assert_called_once_with(
                    "group/project",
                    "repository/tree",
                    {
                        "ref": "main",
                        "path": ".cursor/skills",
                        "recursive": True,
                    },
                )

    async def test_match_files_with_repository_tree_patterns_one_walk(
        self, client: GitLabClient
    ) -> None:
        """Multiple globs under one prefix share a single recursive tree walk."""
        mock_project = {
            "id": "1",
            "path_with_namespace": "group/project",
            "default_branch": "main",
        }
        mock_tree = [
            {
                "type": "blob",
                "name": "plugin.json",
                "path": ".claude-plugin/plugin.json",
            },
            {
                "type": "blob",
                "name": "marketplace.json",
                "path": ".claude-plugin/marketplace.json",
            },
            {"type": "blob", "name": "other.txt", "path": ".claude-plugin/other.txt"},
        ]

        with patch.object(client, "get_project", AsyncMock(return_value=mock_project)):
            with patch.object(
                client.rest,
                "get_paginated_project_resource",
                return_value=async_mock_generator([mock_tree]),
            ) as mock_get_paginated:
                results = []
                async for batch in client._match_files_with_repository_tree_patterns(
                    "group/project",
                    [
                        ".claude-plugin/plugin.json",
                        ".claude-plugin/marketplace.json",
                    ],
                ):
                    results.extend(batch)

                assert sorted(f["path"] for f in results) == [
                    ".claude-plugin/marketplace.json",
                    ".claude-plugin/plugin.json",
                ]
                mock_get_paginated.assert_called_once_with(
                    "group/project",
                    "repository/tree",
                    {
                        "ref": "main",
                        "path": ".claude-plugin",
                        "recursive": False,
                    },
                )

    async def test_match_files_with_repository_tree_pathless_is_recursive(
        self, client: GitLabClient
    ) -> None:
        """A pathless pattern (no directory) walks the whole tree recursively and
        matches by filename anywhere, including subdirectories — mirroring the
        search API's filename: behavior rather than only listing the repo root."""
        mock_project = {
            "id": "1",
            "path_with_namespace": "group/project",
            "default_branch": "main",
        }
        mock_tree = [
            {"type": "blob", "name": "app.yaml", "path": "app.yaml"},
            {"type": "blob", "name": "app.yaml", "path": "config/app.yaml"},
            {"type": "blob", "name": "deep.yaml", "path": "a/b/deep.yaml"},
            {"type": "blob", "name": "notes.md", "path": "docs/notes.md"},
            {"type": "tree", "name": "config", "path": "config"},
        ]

        with patch.object(client, "get_project", AsyncMock(return_value=mock_project)):
            with patch.object(
                client.rest,
                "get_paginated_project_resource",
                return_value=async_mock_generator([mock_tree]),
            ) as mock_get_paginated:
                results = []
                async for batch in client._match_files_with_repository_tree(
                    "group/project", build_search_query("*.yaml")
                ):
                    results.extend(batch)

                # Matches every *.yaml at any depth, not just the repo root.
                assert sorted(f["path"] for f in results) == [
                    "a/b/deep.yaml",
                    "app.yaml",
                    "config/app.yaml",
                ]
                # Whole-repo recursive listing (path empty, recursive True).
                mock_get_paginated.assert_called_once_with(
                    "group/project",
                    "repository/tree",
                    {"ref": "main", "path": "", "recursive": True},
                )

    async def test_match_files_with_repository_tree_missing_project(
        self, client: GitLabClient
    ) -> None:
        """No project resolved → no tree fetched, no results."""
        with patch.object(client, "get_project", AsyncMock(return_value=None)):
            with patch.object(
                client.rest, "get_paginated_project_resource"
            ) as mock_get_paginated:
                results = []
                async for batch in client._match_files_with_repository_tree(
                    "group/missing", build_search_query("*.yaml")
                ):
                    results.extend(batch)

                assert results == []
                mock_get_paginated.assert_not_called()

    @pytest.mark.parametrize(
        "default_branch,expected",
        [
            pytest.param("main", "main", id="main"),
            pytest.param(None, None, id="null"),
            pytest.param("", None, id="empty"),
            pytest.param(_MISSING, None, id="missing"),
        ],
    )
    async def test_project_tree_ref(
        self, client: GitLabClient, default_branch: Any, expected: str | None
    ) -> None:
        project: dict[str, Any] = {"id": "1", "path_with_namespace": "group/project"}
        if default_branch is not _MISSING:
            project["default_branch"] = default_branch
        assert client._project_tree_ref(project) == expected

    async def test_partition_and_log_skipped_projects_without_default_branch(
        self, client: GitLabClient
    ) -> None:
        projects: list[dict[str, Any]] = [
            {"id": "1", "path_with_namespace": "group/ok", "default_branch": "main"},
            {"id": "2", "path_with_namespace": "group/null", "default_branch": None},
            {"id": "3", "path_with_namespace": "group/empty", "default_branch": ""},
            {"id": "4", "path_with_namespace": "group/missing"},
            {
                "id": "5",
                "path_with_namespace": "group/also-ok",
                "default_branch": "master",
            },
            {"id": "6", "path_with_namespace": "group/extra-1"},
            {"id": "7", "path_with_namespace": "group/extra-2"},
            {"id": "8", "path_with_namespace": "group/extra-3"},
        ]
        searchable, skipped = client._partition_projects_with_tree_ref(projects)
        assert [p["path_with_namespace"] for p in searchable] == [
            "group/ok",
            "group/also-ok",
        ]
        assert skipped == [
            "group/null",
            "group/empty",
            "group/missing",
            "group/extra-1",
            "group/extra-2",
            "group/extra-3",
        ]

        with patch("gitlab.clients.gitlab_client.logger") as mock_logger:
            client._log_skipped_projects_without_default_branch(skipped)
            mock_logger.info.assert_called_once()
            message = mock_logger.info.call_args.args[0]
            assert "Skipping 6 project(s) without a default branch" in message
            assert "group/null" in message
            assert "(+1 more)" in message

    @pytest.mark.parametrize(
        "default_branch",
        [
            pytest.param(None, id="null"),
            pytest.param("", id="empty"),
            pytest.param(_MISSING, id="missing"),
        ],
    )
    async def test_match_files_with_repository_tree_without_default_branch(
        self, client: GitLabClient, default_branch: Any
    ) -> None:
        """Projects without a usable default_branch have no tree ref to search."""
        mock_project: dict[str, Any] = {
            "id": "1",
            "path_with_namespace": "group/empty",
        }
        if default_branch is not _MISSING:
            mock_project["default_branch"] = default_branch

        with patch.object(client, "get_project", AsyncMock(return_value=mock_project)):
            with patch.object(
                client.rest, "get_paginated_project_resource"
            ) as mock_get_paginated:
                results = []
                async for batch in client._match_files_with_repository_tree(
                    "group/empty", build_search_query("README.md")
                ):
                    results.extend(batch)

                assert results == []
                mock_get_paginated.assert_not_called()

    async def test_process_file_with_file_reference(self, client: GitLabClient) -> None:
        """Test that parsed file content with file:// reference fetches and resolves content."""
        # Arrange
        file = {
            "path": "config.yaml",
            "project_id": "123",
            "ref": "main",
        }
        mock_file_content = """
        key: value
        ref: file://other_file.txt
        """
        mock_referenced_content = "Referenced content"
        mock_file_data = {
            "content": mock_file_content,
            "path": "config.yaml",
        }
        expected_parsed_content = [
            {
                "key": "value",
                "ref": mock_referenced_content,
            }
        ]

        with (
            patch.object(
                client.rest,
                "get_file_data",
                AsyncMock(return_value=mock_file_data),
            ) as mock_get_file_data,
            patch.object(
                client,
                "get_file_content",
                AsyncMock(return_value=mock_referenced_content),
            ) as mock_get_file_content,
        ):
            # Act
            result = await client._process_file(
                file, context="test_context", skip_parsing=False
            )

            # Assert
            assert result["path"] == "config.yaml"
            assert result["project_id"] == "123"
            assert result["content"] == expected_parsed_content
            mock_get_file_data.assert_called_once_with("123", "config.yaml", "main")
            mock_get_file_content.assert_called_once_with(
                "123", "other_file.txt", "main"
            )

    async def test_process_file_retries_with_default_branch_on_empty_response(
        self, client: GitLabClient
    ) -> None:
        project = {"id": 111, "default_branch": "main"}

        with (
            patch.object(
                client,
                "get_project",
                AsyncMock(return_value=project),
            ) as mock_get_project,
            patch.object(
                client.rest,
                "get_file_data",
                AsyncMock(
                    side_effect=[
                        {},
                        {"content": "hello", "path": "a.yml"},
                    ]
                ),
            ) as mock_get_file_data,
        ):
            result = await client._process_file(
                {"path": "a.yml", "project_id": "111", "ref": "deadbeef"},
                "ctx",
                skip_parsing=True,
            )

        assert result["content"] == "hello"
        mock_get_project.assert_called_once_with("111")
        assert mock_get_file_data.call_args_list == [
            call("111", "a.yml", "deadbeef"),
            call("111", "a.yml", "main"),
        ]

    async def test_process_file_no_retry_when_ref_matches_default_branch(
        self, client: GitLabClient
    ) -> None:
        project = {"id": 111, "default_branch": "main"}

        with (
            patch.object(
                client,
                "get_project",
                AsyncMock(return_value=project),
            ),
            patch.object(
                client.rest,
                "get_file_data",
                AsyncMock(return_value={}),
            ) as mock_get_file_data,
        ):
            result = await client._process_file(
                {"path": "a.yml", "project_id": "111", "ref": "main"},
                "ctx",
                skip_parsing=True,
            )

        assert "content" not in result
        mock_get_file_data.assert_called_once_with("111", "a.yml", "main")

    async def test_process_file_no_retry_when_first_fetch_succeeds(
        self, client: GitLabClient
    ) -> None:
        with patch.object(
            client.rest,
            "get_file_data",
            AsyncMock(return_value={"content": "ok", "path": "a.yml"}),
        ) as mock_get_file_data:
            result = await client._process_file(
                {"path": "a.yml", "project_id": "111", "ref": "deadbeef"},
                "ctx",
                skip_parsing=True,
            )

        assert result["content"] == "ok"
        mock_get_file_data.assert_called_once_with("111", "a.yml", "deadbeef")

    async def test_resolve_file_references_relative_reference(
        self, client: GitLabClient
    ) -> None:
        """Test that a relative file:// reference resolves normally."""
        data = {"ref": "file://other_file.txt"}

        with patch.object(
            client,
            "get_file_content",
            AsyncMock(return_value="Referenced content"),
        ) as mock_get_file_content:
            result = await client._resolve_file_references(data, "123", "main")

        assert result == {"ref": "Referenced content"}
        mock_get_file_content.assert_called_once_with("123", "other_file.txt", "main")

    async def test_resolve_file_references_skips_absolute_triple_slash(
        self, client: GitLabClient
    ) -> None:
        """Test that file:/// (absolute-path URI) references are left untouched and never fetched."""
        data = {"dest": "file:///etc/pki/rpm-gpg/RPM-GPG-KEY-CentOS-7"}

        with patch.object(
            client, "get_file_content", AsyncMock()
        ) as mock_get_file_content:
            result = await client._resolve_file_references(data, "123", "main")

        assert result == {"dest": "file:///etc/pki/rpm-gpg/RPM-GPG-KEY-CentOS-7"}
        mock_get_file_content.assert_not_called()

    async def test_resolve_file_references_leaves_any_leading_slash_variant_unresolved(
        self, client: GitLabClient
    ) -> None:
        """Test that any file:// value with a leading slash after the prefix (i.e. file:///...,
        which is the only way a leading slash can appear there) is skipped rather than fetched
        with a sanitized path -- matching the deprecation note that file:// was never meant to
        carry an absolute path."""
        data = {"ref": "file:////double/leading/slash.txt"}

        with patch.object(
            client, "get_file_content", AsyncMock()
        ) as mock_get_file_content:
            result = await client._resolve_file_references(data, "123", "main")

        assert result == {"ref": "file:////double/leading/slash.txt"}
        mock_get_file_content.assert_not_called()

    async def test_resolve_file_references_best_effort_on_http_error(
        self, client: GitLabClient
    ) -> None:
        """Test that a failed reference fetch (e.g. 400) is logged and left unresolved, not raised."""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {"message": "400 Bad Request"}
        error = httpx.HTTPStatusError(
            "400 Bad Request", request=MagicMock(), response=mock_response
        )
        data = {"ref": "file://missing_file.txt"}

        with patch.object(client, "get_file_content", AsyncMock(side_effect=error)):
            result = await client._resolve_file_references(data, "123", "main")

        assert result == {"ref": "file://missing_file.txt"}

    async def test_resolve_file_references_best_effort_on_transport_error(
        self, client: GitLabClient
    ) -> None:
        """Test that a transport-level failure (timeout/connection error, not an HTTP status
        error) is also caught and left unresolved rather than aborting the resync."""
        error = httpx.ConnectTimeout("Connection timed out")
        data = {"ref": "file://missing_file.txt"}

        with patch.object(client, "get_file_content", AsyncMock(side_effect=error)):
            result = await client._resolve_file_references(data, "123", "main")

        assert result == {"ref": "file://missing_file.txt"}

    async def test_resolve_file_references_nested_structures(
        self, client: GitLabClient
    ) -> None:
        """Test that resolution recurses through nested dicts/lists with mixed reference outcomes."""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {"message": "400 Bad Request"}
        error = httpx.HTTPStatusError(
            "400 Bad Request", request=MagicMock(), response=mock_response
        )
        data = {
            "nested": {
                "resolved": "file://ok.txt",
                "absolute": "file:///abs/path.txt",
            },
            "items": ["file://failing.txt", "plain string"],
        }

        async def side_effect(project_id: str, file_path: str, ref: str) -> str:
            if file_path == "ok.txt":
                return "ok content"
            raise error

        with patch.object(
            client, "get_file_content", AsyncMock(side_effect=side_effect)
        ):
            result = await client._resolve_file_references(data, "123", "main")

        assert result == {
            "nested": {
                "resolved": "ok content",
                "absolute": "file:///abs/path.txt",
            },
            "items": ["file://failing.txt", "plain string"],
        }

    async def test_get_pipeline_jobs(self, client: GitLabClient) -> None:
        """Test fetching jobs through pipelines"""
        # Arrange
        mock_projects = [{"id": 1, "name": "Test Project"}]
        mock_pipelines = [{"id": 1, "name": "Test Pipeline"}]
        mock_jobs = [{"id": 1, "name": "Test Job"}]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            side_effect=[
                async_mock_generator([mock_pipelines]),  # First call for pipelines
                async_mock_generator([mock_jobs]),  # Second call for jobs
            ],
        ) as mock_get_paginated:
            results = []
            async for batch in client.get_pipeline_jobs(mock_projects):
                results.extend(batch)

            assert len(results) == 1
            assert results[0]["id"] == 1
            assert results[0]["name"] == "Test Job"
            # Verify both pipeline and job API calls
            assert mock_get_paginated.call_count == 2
            mock_get_paginated.assert_any_call("1", "pipelines", params=None)
            mock_get_paginated.assert_any_call(
                "1", "pipelines/1/jobs", params={"per_page": 100}
            )

    async def test_get_pipeline_jobs_forwards_pipeline_params(
        self, client: GitLabClient
    ) -> None:
        """pipeline_params should be passed through to the pipelines listing call."""
        mock_projects = [{"id": 1, "name": "Test Project"}]
        mock_pipelines = [{"id": 1, "name": "Test Pipeline"}]
        mock_jobs = [{"id": 1, "name": "Test Job"}]
        pipeline_params = {"status": "success", "ref": "main"}

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            side_effect=[
                async_mock_generator([mock_pipelines]),
                async_mock_generator([mock_jobs]),
            ],
        ) as mock_get_paginated:
            async for _ in client.get_pipeline_jobs(
                mock_projects, pipeline_params=pipeline_params
            ):
                pass

            mock_get_paginated.assert_any_call("1", "pipelines", params=pipeline_params)

    async def test_project_resource(self, client: GitLabClient) -> None:
        """Test project resource fetching delegates to REST client"""
        # Arrange
        mock_pipelines = [{"id": 1, "name": "Test Pipeline"}]
        mock_projects = [{"id": 1, "name": "Test Project"}]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([mock_pipelines]),
        ) as mock_get_project_resource:
            # Act
            results: list[dict[str, Any]] = []
            async for batch in client.get_projects_resource(mock_projects, "pipelines"):
                results.extend(batch)

            # Assert
            assert len(results) == 1
            assert results[0]["id"] == 1
            assert results[0]["name"] == "Test Pipeline"
            mock_get_project_resource.assert_called_once_with(
                "1", "pipelines", params=None
            )

    async def test_project_resource_forwards_params(self, client: GitLabClient) -> None:
        """get_projects_resource should forward the params dict to the REST call."""
        mock_pipelines = [{"id": 1, "name": "Test Pipeline"}]
        mock_projects = [{"id": 1, "name": "Test Project"}]
        params = {"status": "success", "ref": "main"}

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([mock_pipelines]),
        ) as mock_get_project_resource:
            async for _ in client.get_projects_resource(
                mock_projects, "pipelines", params=params
            ):
                pass

            mock_get_project_resource.assert_called_once_with(
                "1", "pipelines", params=params
            )

    async def test_default_params_with_min_access_level(self) -> None:
        """Test that default_params includes min_access_level when configured."""
        # Arrange
        client = GitLabClient("https://gitlab.example.com", "test-token")

        # Act & Assert
        assert client.DEFAULT_PARAMS["all_available"] is True

    async def test_default_params_without_min_access_level(self) -> None:
        """Test that default_params excludes min_access_level when disabled."""
        # Arrange
        client = GitLabClient("https://gitlab.example.com", "test-token")

        # Act & Assert
        assert "min_access_level" not in client.DEFAULT_PARAMS
        assert client.DEFAULT_PARAMS["all_available"] is True

    async def test_get_groups_with_min_access_level(self) -> None:
        """Test that get_groups uses min_access_level when configured."""
        # Arrange
        client = GitLabClient("https://gitlab.example.com", "test-token")
        mock_groups = [{"id": 1, "name": "Test Group"}]

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_groups]),
        ) as mock_get_resource:
            # Act
            results = []
            async for batch in client.get_groups(params={"min_access_level": 40}):
                results.extend(batch)

            # Assert
            assert results == mock_groups
            mock_get_resource.assert_called_once_with(
                "groups", params={"all_available": True, "min_access_level": 40}
            )

    async def test_get_groups_no_min_access_level(self, client: GitLabClient) -> None:
        """Test group fetching without min_access_level filtering"""
        # Arrange
        mock_groups: list[dict[str, Any]] = [{"id": 1, "name": "Test Group"}]
        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_groups]),
        ) as mock_get_groups:
            # Act
            results = []
            async for batch in client.get_groups(params={}):
                results.extend(batch)

            # Assert
            assert results == mock_groups
            mock_get_groups.assert_called_once_with(
                "groups", params={"all_available": True}
            )

    async def test_get_projects_with_min_access_level(
        self, client: GitLabClient
    ) -> None:
        """Test project fetching with min_access_level filtering"""
        # Arrange
        mock_projects: list[dict[str, Any]] = [{"id": 1, "name": "Test Project"}]
        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_projects]),
        ) as mock_get_projects:
            # Act
            results = []
            async for batch in client.get_projects(params={"min_access_level": 50}):
                results.extend(batch)

            # Assert
            assert results == mock_projects
            mock_get_projects.assert_called_once_with(
                "projects", params={"all_available": True, "min_access_level": 50}
            )

    async def test_get_tags(self, client: GitLabClient) -> None:
        """Test fetching tags for projects with enrichment"""
        mock_projects = [
            {"id": 1, "name": "Test Project", "path_with_namespace": "test/project"},
        ]
        mock_tags = [
            {
                "name": "v1.0.0",
                "message": "Release v1.0.0",
                "__project": {"path_with_namespace": "test/project"},
            },
            {
                "name": "v1.1.0",
                "message": "Release v1.1.0",
                "__project": {"path_with_namespace": "test/project"},
            },
        ]

        with patch.object(
            client,
            "get_projects_resource_with_enrichment",
            return_value=async_mock_generator([mock_tags]),
        ) as mock_get_resource_enrichment:
            results = []
            async for batch in client.get_tags(mock_projects, max_concurrent=5):
                results.extend(batch)

            assert len(results) == 2
            assert results[0]["name"] == "v1.0.0"
            assert results[1]["name"] == "v1.1.0"
            assert results[0]["__project"]["path_with_namespace"] == "test/project"
            assert results[1]["__project"]["path_with_namespace"] == "test/project"
            mock_get_resource_enrichment.assert_called_once_with(
                mock_projects, "repository/tags", 5
            )

    async def test_get_releases(self, client: GitLabClient) -> None:
        """Test fetching releases for projects with enrichment"""
        mock_projects = [
            {"id": 1, "name": "Test Project", "path_with_namespace": "test/project"},
        ]
        mock_releases = [
            {
                "name": "v1.0.0",
                "tag_name": "v1.0.0",
                "description": "First release",
                "__project": {"path_with_namespace": "test/project"},
            },
            {
                "name": "v2.0.0",
                "tag_name": "v2.0.0",
                "description": "Second release",
                "__project": {"path_with_namespace": "test/project"},
            },
        ]

        with patch.object(
            client,
            "get_projects_resource_with_enrichment",
            return_value=async_mock_generator([mock_releases]),
        ) as mock_get_resource_enrichment:
            results = []
            async for batch in client.get_releases(mock_projects, max_concurrent=5):
                results.extend(batch)

            assert len(results) == 2
            assert results == mock_releases
            mock_get_resource_enrichment.assert_called_once_with(
                mock_projects, "releases", 5
            )

    async def test_get_single_branch(self, client: GitLabClient) -> None:
        """Test fetching a single branch by name enriches it with the project path"""
        mock_branch = {"name": "main", "protected": True, "merged": False}

        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value=mock_branch),
        ) as mock_request:
            result = await client.get_single_branch("1", "test/project", "main")

            assert result is not None
            assert result["name"] == "main"
            assert result["__project"] == {"path_with_namespace": "test/project"}
            mock_request.assert_called_once_with(
                "GET", "projects/1/repository/branches/main"
            )

    async def test_get_single_branch_encodes_slash_in_branch_name(
        self, client: GitLabClient
    ) -> None:
        """Branch names with slashes (e.g. feature/foo-bar) must be percent-encoded in the URL."""
        mock_branch = {"name": "feature/foo-bar", "protected": False, "merged": False}

        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value=mock_branch),
        ) as mock_request:
            result = await client.get_single_branch(
                "1", "test/project", "feature/foo-bar"
            )

            assert result is not None
            assert result["name"] == "feature/foo-bar"
            mock_request.assert_called_once_with(
                "GET", "projects/1/repository/branches/feature%2Ffoo-bar"
            )

    async def test_get_single_branch_encodes_hash_in_branch_name(
        self, client: GitLabClient
    ) -> None:
        """Branch names with hashes (e.g. bugfix#123) must be percent-encoded in the URL."""
        mock_branch = {"name": "bugfix#123", "protected": False, "merged": False}

        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value=mock_branch),
        ) as mock_request:
            result = await client.get_single_branch("1", "test/project", "bugfix#123")

            assert result is not None
            assert result["name"] == "bugfix#123"
            mock_request.assert_called_once_with(
                "GET", "projects/1/repository/branches/bugfix%23123"
            )

    async def test_get_single_branch_returns_none_on_empty_response(
        self, client: GitLabClient
    ) -> None:
        """Test that get_single_branch returns None when the API returns an empty response"""
        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value={}),
        ):
            result = await client.get_single_branch("1", "test/project", "main")

            assert result is None

    async def test_get_branches_default_only(self, client: GitLabClient) -> None:
        """Test that default_branches_only=True fetches one branch per project by name"""
        mock_projects = [
            {
                "id": 1,
                "path_with_namespace": "test/project",
                "default_branch": "main",
            },
            {
                "id": 2,
                "path_with_namespace": "test/project2",
                "default_branch": "master",
            },
        ]
        mock_branch_1 = {
            "name": "main",
            "__project": {"path_with_namespace": "test/project"},
        }
        mock_branch_2 = {
            "name": "master",
            "__project": {"path_with_namespace": "test/project2"},
        }

        with patch.object(
            client,
            "get_single_branch",
            AsyncMock(side_effect=[mock_branch_1, mock_branch_2]),
        ) as mock_get_single:
            results = []
            async for batch in client.get_branches(
                mock_projects, max_concurrent=5, default_branches_only=True
            ):
                results.extend(batch)

            assert len(results) == 2
            assert results[0]["name"] == "main"
            assert results[1]["name"] == "master"
            mock_get_single.assert_any_call(
                mock_projects[0]["id"],
                mock_projects[0]["path_with_namespace"],
                "main",
            )
            mock_get_single.assert_any_call(
                mock_projects[1]["id"],
                mock_projects[1]["path_with_namespace"],
                "master",
            )

    async def test_get_branches_default_only_skips_project_without_default_branch(
        self, client: GitLabClient
    ) -> None:
        """Test that projects without a default_branch are skipped in default-only mode"""
        mock_projects = [
            {
                "id": 1,
                "path_with_namespace": "test/project",
                "default_branch": "main",
            },
            {
                "id": 2,
                "path_with_namespace": "test/empty",
                "default_branch": None,
            },
        ]
        mock_branch = {
            "name": "main",
            "__project": {"path_with_namespace": "test/project"},
        }

        with patch.object(
            client,
            "get_single_branch",
            AsyncMock(return_value=mock_branch),
        ) as mock_get_single:
            results = []
            async for batch in client.get_branches(
                mock_projects, max_concurrent=5, default_branches_only=True
            ):
                results.extend(batch)

            assert len(results) == 1
            assert results[0]["name"] == "main"
            mock_get_single.assert_called_once_with(
                mock_projects[0]["id"],
                mock_projects[0]["path_with_namespace"],
                "main",
            )

    async def test_get_branches_default_only_logs_and_skips_failed_project(
        self, client: GitLabClient
    ) -> None:
        """Exceptions from individual branch fetches are logged and skipped; successful results are still yielded."""
        mock_projects = [
            {
                "id": 1,
                "path_with_namespace": "test/ok-project",
                "default_branch": "main",
            },
            {
                "id": 2,
                "path_with_namespace": "test/bad-project",
                "default_branch": "main",
            },
        ]
        mock_branch = {
            "name": "main",
            "__project": {"path_with_namespace": "test/ok-project"},
        }
        error = Exception("connection timeout")

        with (
            patch.object(
                client,
                "get_single_branch",
                AsyncMock(side_effect=[mock_branch, error]),
            ),
            patch("gitlab.clients.gitlab_client.logger") as mock_logger,
        ):
            results = []
            async for batch in client.get_branches(
                mock_projects, max_concurrent=5, default_branches_only=True
            ):
                results.extend(batch)

        assert results == [mock_branch]
        mock_logger.error.assert_called_once()
        error_call = mock_logger.error.call_args[0][0]
        assert "test/bad-project" in error_call
        assert "connection timeout" in error_call

    async def test_get_branches_all(self, client: GitLabClient) -> None:
        """Test that default_branches_only=False lists all branches via paginated enrichment"""
        mock_projects = [
            {
                "id": 1,
                "path_with_namespace": "test/project",
                "default_branch": "main",
            },
        ]
        mock_branches = [
            {"name": "main", "__project": {"path_with_namespace": "test/project"}},
            {
                "name": "feature/foo",
                "__project": {"path_with_namespace": "test/project"},
            },
        ]
        params = {"search": "feature"}

        with patch.object(
            client,
            "get_projects_resource_with_enrichment",
            return_value=async_mock_generator([mock_branches]),
        ) as mock_get_resource:
            results = []
            async for batch in client.get_branches(
                mock_projects,
                max_concurrent=5,
                default_branches_only=False,
                params=params,
            ):
                results.extend(batch)

            assert len(results) == 2
            assert results == mock_branches
            mock_get_resource.assert_called_once_with(
                mock_projects, "repository/branches", 5, params=params
            )

    async def test_get_projects_resource_with_enrichment(
        self, client: GitLabClient
    ) -> None:
        """Test fetching project resources with project information enrichment"""
        mock_projects = [
            {"id": 1, "path_with_namespace": "test/project1"},
            {"id": 2, "path_with_namespace": "test/project2"},
        ]
        mock_resource_p1 = [{"id": 101, "name": "Resource 1"}]
        mock_resource_p2 = [{"id": 102, "name": "Resource 2"}]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            side_effect=[
                async_mock_generator([mock_resource_p1]),
                async_mock_generator([mock_resource_p2]),
            ],
        ) as mock_get_paginated:
            results = []
            async for batch in client.get_projects_resource_with_enrichment(
                mock_projects, "issues", max_concurrent=2
            ):
                results.extend(batch)

            assert len(results) == 2
            assert results[0]["id"] == 101
            assert results[0]["__project"]["path_with_namespace"] == "test/project1"
            assert results[1]["id"] == 102
            assert results[1]["__project"]["path_with_namespace"] == "test/project2"
            assert mock_get_paginated.call_count == 2

    async def test_enrich_project_with_included_files(
        self, client: GitLabClient
    ) -> None:
        """Test enriching a project with included file contents."""
        from gitlab.enrichments.included_files import (
            IncludedFilesEnricher,
            ProjectIncludedFilesStrategy,
        )

        project = {
            "id": "123",
            "path_with_namespace": "test/project",
            "default_branch": "main",
        }

        with patch.object(
            client,
            "get_file_content",
            AsyncMock(side_effect=["# README content", "* @owner"]),
        ) as mock_get_file_content:
            enricher = IncludedFilesEnricher(
                client=client,
                strategy=ProjectIncludedFilesStrategy(
                    included_files=["README.md", "CODEOWNERS"]
                ),
            )
            result = (await enricher.enrich_batch([project]))[0]

            assert "__includedFiles" in result
            assert result["__includedFiles"]["README.md"] == "# README content"
            assert result["__includedFiles"]["CODEOWNERS"] == "* @owner"
            assert mock_get_file_content.call_count == 2
            mock_get_file_content.assert_any_call("test/project", "README.md", "main")
            mock_get_file_content.assert_any_call("test/project", "CODEOWNERS", "main")

    async def test_enrich_project_with_included_files_missing_file(
        self, client: GitLabClient
    ) -> None:
        """Test that missing files are stored as None."""
        from gitlab.enrichments.included_files import (
            IncludedFilesEnricher,
            ProjectIncludedFilesStrategy,
        )

        project = {
            "id": "123",
            "path_with_namespace": "test/project",
            "default_branch": "main",
        }

        with patch.object(
            client,
            "get_file_content",
            AsyncMock(side_effect=["# README content", Exception("404 Not Found")]),
        ):
            enricher = IncludedFilesEnricher(
                client=client,
                strategy=ProjectIncludedFilesStrategy(
                    included_files=["README.md", "MISSING.md"]
                ),
            )
            result = (await enricher.enrich_batch([project]))[0]

            assert result["__includedFiles"]["README.md"] == "# README content"
            assert result["__includedFiles"]["MISSING.md"] is None

    async def test_enrich_project_with_included_files_empty_list(
        self, client: GitLabClient
    ) -> None:
        """Test that an empty file list results in an empty __includedFiles dict."""
        from gitlab.enrichments.included_files import (
            IncludedFilesEnricher,
            ProjectIncludedFilesStrategy,
        )

        project = {
            "id": "123",
            "path_with_namespace": "test/project",
            "default_branch": "main",
        }

        enricher = IncludedFilesEnricher(
            client=client,
            strategy=ProjectIncludedFilesStrategy(included_files=[]),
        )
        result = (await enricher.enrich_batch([project]))[0]
        assert result.get("__includedFiles") == {}

    async def test_get_projects_with_included_files(self, client: GitLabClient) -> None:
        """Test that get_projects enriches with included files when specified."""
        mock_projects = [
            {
                "id": "1",
                "name": "Test Project",
                "path_with_namespace": "test/test-project",
                "default_branch": "main",
            }
        ]

        with (
            patch.object(client.rest, "get_paginated_resource") as mock_get_resource,
            patch.object(
                client,
                "get_file_content",
                AsyncMock(return_value="# Hello"),
            ) as mock_get_file_content,
        ):
            mock_get_resource.return_value = async_mock_generator([mock_projects])

            results = []
            async for batch in client.get_projects(
                included_files=["README.md"],
            ):
                results.extend(batch)

            assert len(results) == 1
            assert results[0]["__includedFiles"] == {"README.md": "# Hello"}
            mock_get_file_content.assert_called_once_with(
                "test/test-project", "README.md", "main"
            )

    async def test_get_project_with_included_files(self, client: GitLabClient) -> None:
        """Test that get_project (single) enriches with included files."""
        mock_project = {
            "id": "123",
            "path_with_namespace": "test/project",
            "default_branch": "main",
        }

        with (
            patch.object(
                client.rest,
                "send_api_request",
                AsyncMock(return_value=mock_project),
            ),
            patch.object(
                client,
                "get_file_content",
                AsyncMock(return_value="content"),
            ),
        ):
            result = await client.get_project(
                "test/project", included_files=["README.md"]
            )

            assert "__includedFiles" in result
            assert result["__includedFiles"]["README.md"] == "content"

    async def test_selector_included_files_field(self) -> None:
        """Test that ProjectSelector correctly parses the includedFiles field."""
        from integration import ProjectSelector

        # Test with includedFiles
        selector = ProjectSelector(
            query="true",
            includedFiles=["README.md", "CODEOWNERS"],
        )
        assert selector.included_files == ["README.md", "CODEOWNERS"]

        # Test without includedFiles (default empty list)
        selector_default = ProjectSelector(query="true")
        assert selector_default.included_files == []

    async def test_get_parent_groups(self, client: GitLabClient) -> None:
        """Test that get_parent_groups returns only top-level groups"""
        # Arrange
        page1_groups = [
            {"id": 1, "name": "Child", "parent_id": 3},  # Parent in page 2
            {"id": 2, "name": "Orphan", "parent_id": 999},  # Missing parent
        ]
        page2_groups = [
            {"id": 3, "name": "Parent", "parent_id": None},  # True top-level
            {"id": 4, "name": "Child of Parent", "parent_id": 3},  # Child of parent
        ]

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([page1_groups, page2_groups]),
        ):
            # Act
            results = []
            async for batch in client.get_parent_groups():
                results.extend(batch)

            # Assert - only top-level groups returned
            assert len(results) == 2
            result_ids = {group["id"] for group in results}
            assert result_ids == {2, 3}  # Orphan and Parent, not children

    # ------------------------------------------------------------------
    # is_bot_member helper
    # ------------------------------------------------------------------

    def test_is_bot_member_bot_field_true(self) -> None:
        """bot=True in the API response → is a bot."""
        assert is_bot_member({"username": "anyone", "bot": True}) is True

    def test_is_bot_member_bot_field_false(self) -> None:
        """bot=False (or absent) → not a bot, regardless of username."""
        assert (
            is_bot_member({"username": "project_1_bot_abc123", "bot": False}) is False
        )

    def test_is_bot_member_bot_field_none_username_pattern_project(self) -> None:
        """Members API returns bot=None; fall back to project-bot username pattern."""
        member = {
            "username": "project_80799742_bot_b13ca8f587d7496b21a2e969f20cae21",
            "bot": None,
        }
        assert is_bot_member(member) is True

    def test_is_bot_member_bot_field_none_username_pattern_group(self) -> None:
        """Group access-token bot username pattern is also detected."""
        member = {"username": "group_12345_bot_deadbeef01234567", "bot": None}
        assert is_bot_member(member) is True

    def test_is_bot_member_regular_user_with_bot_in_name(self) -> None:
        """A regular user whose name contains 'bot' is NOT flagged."""
        assert is_bot_member({"username": "botner-elay", "bot": None}) is False
        assert is_bot_member({"username": "robotics-team", "bot": None}) is False

    def test_is_bot_member_empty_dict(self) -> None:
        """Missing both fields → not a bot."""
        assert is_bot_member({}) is False

    # ------------------------------------------------------------------
    # get_project_members — bot filtering with username-pattern fallback
    # ------------------------------------------------------------------

    async def test_get_project_members_filters_bot_by_username_pattern(
        self, client: GitLabClient
    ) -> None:
        """When the members API omits the bot field (None), the username pattern filters bots."""
        mock_members = [
            {"id": 1, "username": "regular-user", "bot": None},
            {
                "id": 2,
                "username": "project_99_bot_cafebabe12345678",
                "bot": None,
            },
        ]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([mock_members]),
        ):
            results_no_bots = []
            async for batch in client.get_project_members(
                "99", include_bot_members=False, include_inherited_members=False
            ):
                results_no_bots.extend(batch)

            assert len(results_no_bots) == 1
            assert results_no_bots[0]["username"] == "regular-user"

    async def test_get_project_members_includes_bot_when_flag_true(
        self, client: GitLabClient
    ) -> None:
        """With include_bot_members=True, bot users are included regardless of detection."""
        mock_members = [
            {"id": 1, "username": "regular-user", "bot": None},
            {"id": 2, "username": "project_99_bot_cafebabe12345678", "bot": None},
        ]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([mock_members]),
        ):
            results_with_bots = []
            async for batch in client.get_project_members(
                "99", include_bot_members=True, include_inherited_members=False
            ):
                results_with_bots.extend(batch)

            assert len(results_with_bots) == 2

    # ------------------------------------------------------------------
    # get_group_members — bot filtering with username-pattern fallback
    # ------------------------------------------------------------------

    async def test_get_group_members_filters_bot_by_username_pattern(
        self, client: GitLabClient
    ) -> None:
        """Members API returns bot=None; group bot usernames are still filtered out."""
        mock_members = [
            {"id": 1, "username": "normal-dev", "bot": None},
            {"id": 2, "username": "group_42_bot_0011223344556677", "bot": None},
        ]

        with patch.object(
            client.rest,
            "get_paginated_group_resource",
            return_value=async_mock_generator([mock_members]),
        ):
            results = []
            async for batch in client.get_group_members(
                "42", include_bot_members=False, include_inherited_members=False
            ):
                results.extend(batch)

            assert len(results) == 1
            assert results[0]["username"] == "normal-dev"

    # ------------------------------------------------------------------
    # get_projects — marked_for_deletion_at filter
    # ------------------------------------------------------------------

    async def test_get_projects_excludes_pending_deletion(
        self, client: GitLabClient
    ) -> None:
        """Projects with marked_for_deletion_at set are excluded from the batch."""
        mock_projects = [
            {"id": 1, "name": "active-project", "marked_for_deletion_at": None},
            {
                "id": 2,
                "name": "deleted-project",
                "marked_for_deletion_at": "2026-04-01T00:00:00.000Z",
            },
            {"id": 3, "name": "another-active"},
        ]

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_projects]),
        ):
            results = []
            async for batch in client.get_projects():
                results.extend(batch)

            assert len(results) == 2
            ids = {p["id"] for p in results}
            assert ids == {1, 3}

    async def test_get_projects_all_pending_deletion_yields_nothing(
        self, client: GitLabClient
    ) -> None:
        """If every project in a batch is pending deletion, the batch is not yielded."""
        mock_projects = [
            {"id": 1, "marked_for_deletion_at": "2026-04-01T00:00:00.000Z"},
            {"id": 2, "marked_for_deletion_at": "2026-04-02T00:00:00.000Z"},
        ]

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_projects]),
        ):
            results = []
            async for batch in client.get_projects():
                results.extend(batch)

            assert results == []

    # ------------------------------------------------------------------
    # get_groups — marked_for_deletion_on filter
    # ------------------------------------------------------------------

    async def test_get_groups_excludes_pending_deletion(
        self, client: GitLabClient
    ) -> None:
        """Groups with marked_for_deletion_on set are excluded from the batch."""
        mock_groups = [
            {"id": 10, "name": "active-group", "marked_for_deletion_on": None},
            {
                "id": 11,
                "name": "deleted-group",
                "marked_for_deletion_on": "2026-04-01",
            },
        ]

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_groups]),
        ):
            results = []
            async for batch in client.get_groups():
                results.extend(batch)

            assert len(results) == 1
            assert results[0]["id"] == 10

    async def test_get_groups_no_min_access_level_passes_empty_params(
        self, client: GitLabClient
    ) -> None:
        """get_groups with no params still applies the deletion filter."""
        mock_groups = [{"id": 20, "name": "good-group"}]

        with patch.object(
            client.rest,
            "get_paginated_resource",
            return_value=async_mock_generator([mock_groups]),
        ):
            results = []
            async for batch in client.get_groups():
                results.extend(batch)

            assert len(results) == 1

    async def test_get_deployments_enriches_each_deployment_with_full_project(
        self, client: GitLabClient
    ) -> None:
        project = {
            "id": 1,
            "path_with_namespace": "group/project",
            "name": "Test Project",
            "web_url": "https://gitlab.example.com/group/project",
        }
        mock_deployments = [
            {"id": 10, "status": "success", "ref": "main"},
            {"id": 11, "status": "failed", "ref": "main"},
        ]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([mock_deployments]),
        ):
            results = []
            async for batch in client.get_deployments([project]):
                results.extend(batch)

        assert len(results) == 2
        assert all(result["__project"] == project for result in results)

    async def test_get_deployments_passes_params_to_rest_client(
        self, client: GitLabClient
    ) -> None:
        project = {"id": 1, "path_with_namespace": "group/project"}
        params = {"status": "success", "environment": "production"}

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([[]]),
        ) as mock_get_paginated:
            async for _ in client.get_deployments([project], params=params):
                pass

        mock_get_paginated.assert_called_once_with("1", "deployments", params=params)

    async def test_get_deployments_yields_nothing_when_project_has_no_deployments(
        self, client: GitLabClient
    ) -> None:
        project = {"id": 1, "path_with_namespace": "group/project"}

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([[]]),
        ):
            results = []
            async for batch in client.get_deployments([project]):
                results.extend(batch)

        assert results == []

    async def test_get_deployments_fans_out_across_multiple_projects_tagging_each_deployment_with_its_own_project(
        self, client: GitLabClient
    ) -> None:
        project_a = {"id": 1, "path_with_namespace": "group/project-a"}
        project_b = {"id": 2, "path_with_namespace": "group/project-b"}
        deployments_a = [{"id": 10, "status": "success"}]
        deployments_b = [{"id": 20, "status": "success"}]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            side_effect=[
                async_mock_generator([deployments_a]),
                async_mock_generator([deployments_b]),
            ],
        ):
            results = []
            async for batch in client.get_deployments([project_a, project_b]):
                results.extend(batch)

        assert len(results) == 2
        project_paths = {r["__project"]["path_with_namespace"] for r in results}
        assert project_paths == {"group/project-a", "group/project-b"}

    async def test_get_single_deployment_returns_deployment_for_given_ids(
        self, client: GitLabClient
    ) -> None:
        project_id = 123
        deployment_id = 456
        mock_deployment = {
            "id": deployment_id,
            "iid": 1,
            "status": "success",
            "ref": "main",
        }

        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value=mock_deployment),
        ) as mock_send_request:
            result = await client.get_single_deployment(project_id, deployment_id)

        assert result == mock_deployment
        mock_send_request.assert_called_once_with(
            "GET", f"projects/{project_id}/deployments/{deployment_id}"
        )

    async def test_get_single_deployment_returns_none_when_api_returns_empty(
        self, client: GitLabClient
    ) -> None:
        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value={}),
        ):
            result = await client.get_single_deployment(123, 456)

        assert result is None

    async def test_get_single_deployment_url_encodes_string_project_path(
        self, client: GitLabClient
    ) -> None:
        deployment_id = 42
        mock_deployment = {"id": deployment_id, "status": "success"}

        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(return_value=mock_deployment),
        ) as mock_send_request:
            await client.get_single_deployment("group/project", deployment_id)

        mock_send_request.assert_called_once_with(
            "GET", "projects/group%2Fproject/deployments/42"
        )

    async def test_enrich_project_resources_skips_project_on_status_code_in_skip_set(
        self, client: GitLabClient
    ) -> None:
        project = {"id": 1, "path_with_namespace": "group/project"}
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {"message": "Environments are not available"}
        error = httpx.HTTPStatusError(
            "400", request=MagicMock(), response=mock_response
        )

        results = []
        async for batch in client._enrich_project_resources(
            project,
            async_raising_generator(error),
            full_project_enrichment=True,
            skip_http_errors=frozenset({400}),
        ):
            results.extend(batch)

        assert results == []

    async def test_enrich_project_resources_reraises_when_status_code_not_in_skip_set(
        self, client: GitLabClient
    ) -> None:
        project = {"id": 1, "path_with_namespace": "group/project"}
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {"message": "Environments are not available"}
        error = httpx.HTTPStatusError(
            "400", request=MagicMock(), response=mock_response
        )

        with pytest.raises(httpx.HTTPStatusError):
            async for _ in client._enrich_project_resources(
                project,
                async_raising_generator(error),
                full_project_enrichment=True,
                skip_http_errors=frozenset(),
            ):
                pass

    async def test_enrich_project_resources_reraises_non_matching_status_code(
        self, client: GitLabClient
    ) -> None:
        project = {"id": 1, "path_with_namespace": "group/project"}
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.json.return_value = {"message": "Internal Server Error"}
        error = httpx.HTTPStatusError(
            "500", request=MagicMock(), response=mock_response
        )

        with pytest.raises(httpx.HTTPStatusError):
            async for _ in client._enrich_project_resources(
                project,
                async_raising_generator(error),
                full_project_enrichment=True,
                skip_http_errors=frozenset({400}),
            ):
                pass

    async def test_get_deployments_skips_project_without_environments_and_continues_with_others(
        self, client: GitLabClient
    ) -> None:
        project_with_envs = {"id": 1, "path_with_namespace": "group/has-envs"}
        project_without_envs = {"id": 2, "path_with_namespace": "group/no-envs"}

        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {"message": "404 Environment Not Found"}
        error = httpx.HTTPStatusError(
            "400", request=MagicMock(), response=mock_response
        )

        def side_effect(
            project_id: str, resource_type: str, params: Any = None
        ) -> AsyncGenerator[Any, None]:
            if project_id == "2":
                return async_raising_generator(error)
            return async_mock_generator([[{"id": 10, "status": "success"}]])

        with patch.object(
            client.rest, "get_paginated_project_resource", side_effect=side_effect
        ):
            results = []
            async for batch in client.get_deployments(
                [project_with_envs, project_without_envs]
            ):
                results.extend(batch)

        assert len(results) == 1
        assert results[0]["id"] == 10
        assert results[0]["__project"] == project_with_envs

    async def test_get_deployments_returns_empty_when_all_projects_return_400(
        self, client: GitLabClient
    ) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {"message": "404 Environment Not Found"}
        error = httpx.HTTPStatusError(
            "400", request=MagicMock(), response=mock_response
        )

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            side_effect=lambda *a, **kw: async_raising_generator(error),
        ):
            results = []
            async for batch in client.get_deployments(
                [
                    {"id": 1, "path_with_namespace": "group/a"},
                    {"id": 2, "path_with_namespace": "group/b"},
                ]
            ):
                results.extend(batch)

        assert results == []

    async def test_get_deployments_propagates_non_400_errors(
        self, client: GitLabClient
    ) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.json.return_value = {"message": "Internal Server Error"}
        error = httpx.HTTPStatusError(
            "500", request=MagicMock(), response=mock_response
        )

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            side_effect=lambda *a, **kw: async_raising_generator(error),
        ):
            with pytest.raises(httpx.HTTPStatusError):
                async for _ in client.get_deployments(
                    [{"id": 1, "path_with_namespace": "group/a"}]
                ):
                    pass

    async def test_list_merge_request_note_award_emojis_paginates(
        self, client: GitLabClient
    ) -> None:
        first_page = [{"id": i, "name": f"emoji{i}"} for i in range(100)]
        second_page = [{"id": 100, "name": "thumbsup"}]
        with patch.object(
            client.rest,
            "send_api_request",
            AsyncMock(side_effect=[first_page, second_page]),
        ) as mock_request:
            awards = await client.list_merge_request_note_award_emojis("g/p", 1, 2)

        assert awards is not None
        assert len(awards) == 101
        assert awards[-1].name == "thumbsup"
        path = "projects/g%2Fp/merge_requests/1/notes/2/award_emoji"
        assert mock_request.call_args_list == [
            call("GET", path, params={"per_page": 100, "page": 1}),
            call("GET", path, params={"per_page": 100, "page": 2}),
        ]

    async def test_list_merge_request_note_award_emojis_returns_none_on_access_error(
        self, client: GitLabClient
    ) -> None:
        # send_api_request returns {} for a GET 403/404
        with patch.object(client.rest, "send_api_request", AsyncMock(return_value={})):
            awards = await client.list_merge_request_note_award_emojis("g/p", 1, 2)

        assert awards is None
