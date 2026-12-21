from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from port_ocean.cache.memory import InMemoryCacheProvider
from port_ocean.context.ocean import ocean

from clients.exceptions import (
    AgentTasksAccessError,
    OrganizationNotFoundError,
    ResourceUnavailableError,
)
from clients.github_client import GitHubClient

BASE_URL = "https://api.github.com"
TOKEN = "test-token"

ORG = {"login": "my-org", "id": 2001}
ACTIVE_REPO = {"name": "my-repo", "id": 3001, "archived": False}
ARCHIVED_REPO = {"name": "old-repo", "id": 3002, "archived": True}
OTHER_REPO = {"name": "other-repo", "id": 3003, "archived": False}


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    try:
        mock_ocean_app = MagicMock()
        mock_ocean_app.config.integration.config = {
            "github_token": TOKEN,
            "github_host": BASE_URL,
        }
        mock_ocean_app.integration_router = MagicMock()
        mock_ocean_app.port_client = MagicMock()
        mock_ocean_app.cache_provider = AsyncMock()
        mock_ocean_app.cache_provider.get.return_value = None
        initialize_port_ocean_context(mock_ocean_app)
    except PortOceanContextAlreadyInitializedError:
        pass


@pytest.fixture
def github_client() -> GitHubClient:
    return GitHubClient(base_url=BASE_URL, token=TOKEN, organization="my-org")


def _json_response(body: Any, headers: dict[str, str] | None = None) -> MagicMock:
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = body
    response.headers = headers or {}
    return response


def _task(task_id: str, session_count: int, creator_id: int = 1001) -> dict[str, Any]:
    return {
        "id": task_id,
        "name": f"Task {task_id}",
        "state": "completed",
        "creator": {"id": creator_id},
        "session_count": session_count,
        "archived_at": None,
    }


def _session(session_id: str, task_id: str, completed: bool = True) -> dict[str, Any]:
    return {
        "id": session_id,
        "task_id": task_id,
        "state": "completed" if completed else "in_progress",
        "user": {"id": 1002},
        "created_at": "2026-12-02T19:32:57.540764196Z",
        "completed_at": "2026-12-02T19:34:43Z" if completed else None,
    }


class FakeGitHub:
    """Routes _send_api_request calls by path and records them."""

    def __init__(
        self,
        tasks: list[dict[str, Any]],
        sessions_by_task: dict[str, list[dict[str, Any]] | None],
        repositories: list[dict[str, Any]] | None = None,
        unavailable_repositories: set[str] | None = None,
    ) -> None:
        self.tasks = tasks
        self.sessions_by_task = sessions_by_task
        self.repositories = repositories or [ACTIVE_REPO, ARCHIVED_REPO]
        # Repos whose task listing answers 403 or 404 (_send_api_request: None).
        self.unavailable_repositories = unavailable_repositories or set()
        self.paths: list[str] = []

    async def __call__(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        ignore_status_code: list[int] | None = None,
    ) -> MagicMock | None:
        self.paths.append(path)
        if path == "orgs/my-org":
            return _json_response(ORG)
        if path == "orgs/my-org/repos":
            return _json_response(self.repositories)
        if path.startswith("agents/repos/my-org/") and path.endswith("/tasks"):
            repo = path.split("/")[3]
            if repo in self.unavailable_repositories:
                return None
            return _json_response({"tasks": self.tasks})
        if path.startswith("agents/repos/my-org/my-repo/tasks/"):
            task_id = path.rsplit("/", 1)[1]
            sessions = self.sessions_by_task.get(task_id)
            if sessions is None:
                return None
            return _json_response({"id": task_id, "sessions": sessions})
        if path.startswith("user/"):
            user_id = int(path.rsplit("/", 1)[1])
            return _json_response({"id": user_id, "login": f"user-{user_id}"})
        raise AssertionError(f"Unexpected request to {path}")


@pytest.mark.asyncio
async def test_paginated_data_reads_response_key_and_follows_cursor(
    github_client: GitHubClient,
) -> None:
    first = _json_response(
        {"tasks": [{"id": "a"}]},
        {"Link": f'<{BASE_URL}/agents/tasks?cursor=abc>; rel="next"'},
    )
    second = _json_response(
        {"tasks": [{"id": "b"}]},
        {"Link": f'<{BASE_URL}/agents/tasks?cursor=def>; rel="next"'},
    )
    last = _json_response(
        {"tasks": []},
        {"Link": f'<{BASE_URL}/agents/tasks?cursor=ghi>; rel="next"'},
    )
    send = AsyncMock(side_effect=[first, second, last])

    with patch.object(github_client, "_send_api_request", new=send):
        results = [
            item
            async for page in github_client._get_paginated_data(
                "agents/tasks", params={"sort": "updated_at"}, response_key="tasks"
            )
            for item in page
        ]

    assert results == [{"id": "a"}, {"id": "b"}]
    assert send.call_count == 3
    first_params = send.call_args_list[0].kwargs["params"]
    assert first_params["sort"] == "updated_at"
    assert send.call_args_list[1].kwargs["path"] == "/agents/tasks?cursor=abc"
    assert send.call_args_list[1].kwargs["params"]["cursor"] == ["abc"]


@pytest.mark.asyncio
async def test_get_organization_reads_configured_organization(
    github_client: GitHubClient,
) -> None:
    fake = FakeGitHub([], {})
    with patch.object(github_client, "_send_api_request", new=fake):
        organization = await github_client.get_organization()

    assert organization == ORG
    assert fake.paths == ["orgs/my-org"]


@pytest.mark.asyncio
async def test_get_organizations_lists_accessible_organizations_even_if_configured(
    github_client: GitHubClient,
) -> None:
    other_org = {"login": "other-org", "id": 2002}
    send = AsyncMock(return_value=_json_response([ORG, other_org]))
    with patch.object(github_client, "_send_api_request", new=send):
        organizations = [
            org async for page in github_client.get_organizations() for org in page
        ]

    assert organizations == [ORG, other_org]
    assert send.call_args.kwargs["path"] == "user/orgs"


@pytest.mark.asyncio
async def test_fetch_tasks_enriches_and_caches_users(
    github_client: GitHubClient,
) -> None:
    fake = FakeGitHub([_task("t1", 1), _task("t2", 0), _task("t3", 2)], {})
    with patch.object(github_client, "_send_api_request", new=fake):
        tasks = [
            task
            async for batch in github_client.fetch_copilot_agent_tasks()
            for task in batch
        ]

    assert [task["id"] for task in tasks] == ["t1", "t2", "t3"]
    for task in tasks:
        assert task["__organization"] == ORG
        assert task["__repository"] == "my-repo"
        assert task["__repository_object"] == ACTIVE_REPO
        assert task["__creator"] == {"id": 1001, "login": "user-1001"}
    assert fake.paths.count("user/1001") == 1
    assert not any("old-repo" in path for path in fake.paths)
    assert not any(
        path.startswith("agents/repos/my-org/my-repo/tasks/") for path in fake.paths
    )


@pytest.mark.asyncio
async def test_fetch_sessions_flattens_and_skips_tasks_without_sessions(
    github_client: GitHubClient,
) -> None:
    fake = FakeGitHub(
        [_task("t1", 1), _task("t2", 0), _task("t3", 2), _task("t4", 1)],
        {
            "t1": [_session("s1", "t1")],
            "t3": [_session("s3a", "t3"), _session("s3b", "t3", completed=False)],
            # t4: the detail call returns nothing (404); its sessions are skipped.
        },
    )
    with patch.object(github_client, "_send_api_request", new=fake):
        sessions = [
            session
            async for batch in github_client.fetch_copilot_agent_sessions()
            for session in batch
        ]

    assert [session["id"] for session in sessions] == ["s1", "s3a", "s3b"]
    assert "agents/repos/my-org/my-repo/tasks/t2" not in fake.paths
    assert "agents/repos/my-org/my-repo/tasks/t4" in fake.paths

    first = sessions[0]
    assert first["__task"] == _task("t1", 1)
    assert first["__repository"] == "my-repo"
    assert first["__repository_object"] == ACTIVE_REPO
    assert first["__organization"] == ORG
    assert first["__user"] == {"id": 1002, "login": "user-1002"}
    assert first["__duration_seconds"] == pytest.approx(105.459, abs=0.001)
    assert sessions[2]["__duration_seconds"] is None
    assert fake.paths.count("user/1002") == 1


def test_duration_seconds_handles_bad_timestamps() -> None:
    assert (
        GitHubClient._duration_seconds(
            {"created_at": "not-a-date", "completed_at": "2026-12-02T19:34:43Z"}
        )
        is None
    )


@pytest.mark.asyncio
async def test_user_lookup_falls_back_to_id_and_does_not_cache_failures(
    github_client: GitHubClient,
) -> None:
    send = AsyncMock(return_value=None)
    with patch.object(github_client, "_send_api_request", new=send):
        assert await github_client.get_user_by_id(42) == {"id": 42}
        assert await github_client.get_user_by_id(42) == {"id": 42}
    assert send.call_count == 2


@pytest.mark.asyncio
async def test_clear_user_cache_looks_users_up_again(
    github_client: GitHubClient,
) -> None:
    fake = FakeGitHub([], {})
    with patch.object(github_client, "_send_api_request", new=fake):
        await github_client.get_user_by_id(7)
        await github_client.get_user_by_id(7)
        github_client.clear_user_cache()
        await github_client.get_user_by_id(7)
    assert fake.paths.count("user/7") == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(("share", "expected_list_calls"), [(True, 1), (False, 2)])
async def test_task_listing_is_shared_between_kinds_only_when_asked(
    github_client: GitHubClient, share: bool, expected_list_calls: int
) -> None:
    fake = FakeGitHub([_task("t1", 1)], {"t1": [_session("s1", "t1")]})
    with (
        patch.object(github_client, "_send_api_request", new=fake),
        patch.object(ocean.app, "cache_provider", InMemoryCacheProvider()),
    ):
        tasks = [
            task
            async for batch in github_client.fetch_copilot_agent_tasks(share)
            for task in batch
        ]
        sessions = [
            session
            async for batch in github_client.fetch_copilot_agent_sessions(share)
            for session in batch
        ]

    assert [task["id"] for task in tasks] == ["t1"]
    assert [session["id"] for session in sessions] == ["s1"]
    assert fake.paths.count("agents/repos/my-org/my-repo/tasks") == expected_list_calls
    assert fake.paths.count("orgs/my-org/repos") == expected_list_calls


def _http_response(
    status_code: int,
    headers: dict[str, str] | None = None,
    json: Any = None,
) -> httpx.Response:
    return httpx.Response(
        status_code,
        headers=headers or {},
        json=json if json is not None else {},
        request=httpx.Request("GET", f"{BASE_URL}/agents/repos/my-org/my-repo/tasks"),
    )


@pytest.mark.asyncio
async def test_permission_403_is_ignored(github_client: GitHubClient) -> None:
    request = AsyncMock(
        return_value=_http_response(
            403,
            {"x-ratelimit-remaining": "42"},
            {"message": "Resource not accessible by personal access token"},
        )
    )
    with patch.object(github_client._client, "request", new=request):
        response = await github_client._send_api_request(
            "get", "agents/repos/my-org/my-repo/tasks", ignore_status_code=[403]
        )
    assert response is None


@pytest.mark.asyncio
async def test_rate_limited_403_raises_even_if_403_is_ignored(
    github_client: GitHubClient,
) -> None:
    # What the transport hands back once it has run out of retries.
    request = AsyncMock(
        return_value=_http_response(
            403,
            {"x-ratelimit-remaining": "4999"},
            {"message": "You have exceeded a secondary rate limit."},
        )
    )
    with (
        patch.object(github_client._client, "request", new=request),
        pytest.raises(httpx.HTTPStatusError),
    ):
        await github_client._send_api_request(
            "get", "agents/repos/my-org/my-repo/tasks", ignore_status_code=[403]
        )


@pytest.mark.asyncio
async def test_configured_organization_not_found_raises(
    github_client: GitHubClient,
) -> None:
    # _send_api_request returns None for a 404.
    send = AsyncMock(return_value=None)
    with (
        patch.object(github_client, "_send_api_request", new=send),
        pytest.raises(OrganizationNotFoundError),
    ):
        await github_client.get_organization()


@pytest.mark.asyncio
async def test_agent_tasks_without_configured_organization_raise() -> None:
    client = GitHubClient(base_url=BASE_URL, token=TOKEN)
    send = AsyncMock()
    with (
        patch.object(client, "_send_api_request", new=send),
        pytest.raises(ValueError, match="githubOrganization"),
    ):
        async for _ in client.fetch_copilot_agent_tasks():
            pass
    send.assert_not_called()


@pytest.mark.asyncio
async def test_repository_agent_tasks_raise_when_unavailable(
    github_client: GitHubClient,
) -> None:
    fake = FakeGitHub([_task("t1", 1)], {}, unavailable_repositories={"my-repo"})
    with (
        patch.object(github_client, "_send_api_request", new=fake),
        pytest.raises(ResourceUnavailableError),
    ):
        async for _ in github_client.get_repository_agent_tasks(ORG, ACTIVE_REPO):
            pass


@pytest.mark.asyncio
async def test_unavailable_repositories_are_skipped_when_others_are_read(
    github_client: GitHubClient,
) -> None:
    fake = FakeGitHub(
        [_task("t1", 1)],
        {},
        repositories=[ACTIVE_REPO, OTHER_REPO],
        unavailable_repositories={"other-repo"},
    )
    with patch.object(github_client, "_send_api_request", new=fake):
        tasks = [
            task
            async for batch in github_client.fetch_copilot_agent_tasks()
            for task in batch
        ]

    assert [(task["id"], task["__repository"]) for task in tasks] == [("t1", "my-repo")]
    assert "agents/repos/my-org/other-repo/tasks" in fake.paths


@pytest.mark.asyncio
async def test_agent_tasks_raise_when_every_repository_is_unavailable(
    github_client: GitHubClient,
) -> None:
    fake = FakeGitHub(
        [_task("t1", 1)],
        {},
        repositories=[ACTIVE_REPO, OTHER_REPO],
        unavailable_repositories={"my-repo", "other-repo"},
    )
    with (
        patch.object(github_client, "_send_api_request", new=fake),
        pytest.raises(AgentTasksAccessError, match="Agent tasks: Read"),
    ):
        async for _ in github_client.fetch_copilot_agent_tasks():
            pass


@pytest.mark.asyncio
async def test_agent_tasks_of_organization_without_repositories_are_empty(
    github_client: GitHubClient,
) -> None:
    fake = FakeGitHub([], {}, repositories=[ARCHIVED_REPO])
    with patch.object(github_client, "_send_api_request", new=fake):
        batches = [batch async for batch in github_client.fetch_copilot_agent_tasks()]
    assert batches == []


@pytest.mark.asyncio
async def test_task_detail_403_raises(github_client: GitHubClient) -> None:
    request = AsyncMock(
        return_value=_http_response(
            403,
            {"x-ratelimit-remaining": "42"},
            {"message": "Resource not accessible by personal access token"},
        )
    )
    with (
        patch.object(github_client._client, "request", new=request),
        pytest.raises(httpx.HTTPStatusError),
    ):
        await github_client.get_agent_task_sessions(ORG, ACTIVE_REPO, "t1")
