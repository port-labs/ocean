from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError
from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY

from gitlab.clients.probe_models import ProbeProject
from gitlab.clients.gitlab_client import GitLabClient


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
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


@pytest.fixture
def client() -> GitLabClient:
    return GitLabClient("https://gitlab.example.com", "test-token")


def response(status_code: int, body: object) -> httpx.Response:
    request = httpx.Request("GET", "https://gitlab.example.com/api/v4/projects")
    return httpx.Response(status_code, json=body, request=request)


@pytest.mark.asyncio
async def test_probe_request_is_not_retried_and_returns_the_list(
    client: GitLabClient,
) -> None:
    with patch.object(
        client.rest._client,
        "request",
        AsyncMock(return_value=response(200, [{"id": 1}])),
    ) as request:
        assert await client.list_group_projects_sample(5, 20) == [ProbeProject(id=1)]

    kwargs = request.call_args.kwargs
    assert kwargs["url"] == "https://gitlab.example.com/api/v4/groups/5/projects"
    assert kwargs["params"] == {
        "include_subgroups": True,
        "with_shared": False,
        "min_access_level": 20,
        "per_page": 1,
    }
    assert kwargs["extensions"] == {SKIP_RETRY_EXTENSION_KEY: True}


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [403, 404])
async def test_probe_request_raises_instead_of_returning_empty(
    client: GitLabClient, status_code: int
) -> None:
    """send_api_request turns a GET 403 or 404 into {}, which would hide a denial."""
    with patch.object(
        client.rest._client,
        "request",
        AsyncMock(return_value=response(status_code, {"message": "denied"})),
    ):
        with pytest.raises(httpx.HTTPStatusError) as error:
            await client.list_member_groups()

    assert error.value.response.status_code == status_code


@pytest.mark.asyncio
async def test_probe_request_does_not_refresh_the_token_on_401(
    client: GitLabClient,
) -> None:
    with (
        patch.object(
            client.rest._client,
            "request",
            AsyncMock(return_value=response(401, {"message": "401 Unauthorized"})),
        ) as request,
        patch.object(client.rest, "_refresh_token", AsyncMock()) as refresh,
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await client.list_member_groups()

    refresh.assert_not_awaited()
    request.assert_awaited_once()


@pytest.mark.asyncio
async def test_member_groups_are_listed_with_all_available_off(
    client: GitLabClient,
) -> None:
    """all_available=true can answer 500 on gitlab.com and is the default for an
    administrator, so the probe asks explicitly for the token's own groups."""
    with patch.object(
        client.rest._client, "request", AsyncMock(return_value=response(200, []))
    ) as request:
        assert await client.list_member_groups() == []

    assert request.call_args.kwargs["url"] == "https://gitlab.example.com/api/v4/groups"
    assert request.call_args.kwargs["params"] == {
        "all_available": False,
        "per_page": 100,
        "page": 1,
    }


@pytest.mark.asyncio
async def test_member_project_sample_asks_for_one_project_at_the_given_role(
    client: GitLabClient,
) -> None:
    with patch.object(
        client.rest._client, "request", AsyncMock(return_value=response(200, []))
    ) as request:
        await client.list_member_projects_sample(20)

    assert (
        request.call_args.kwargs["url"] == "https://gitlab.example.com/api/v4/projects"
    )
    assert request.call_args.kwargs["params"] == {
        "membership": True,
        "min_access_level": 20,
        "per_page": 1,
    }
    assert request.call_args.kwargs["extensions"] == {SKIP_RETRY_EXTENSION_KEY: True}


@pytest.mark.asyncio
async def test_member_groups_are_listed_page_by_page(client: GitLabClient) -> None:
    pages = [
        response(200, [{"id": i, "full_path": f"group-{i}"} for i in range(100)]),
        response(200, [{"id": 100, "full_path": "group-100"}]),
    ]
    with patch.object(
        client.rest._client, "request", AsyncMock(side_effect=pages)
    ) as request:
        groups = await client.list_member_groups()

    assert len(groups) == 101
    assert [c.kwargs["params"]["page"] for c in request.call_args_list] == [1, 2]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "argument", "path", "params"),
    [
        ("list_group_members_sample", 2, "groups/2/members", {"per_page": 1}),
        ("list_group_issues_sample", 2, "groups/2/issues", {"per_page": 1}),
        (
            "list_group_merge_requests_sample",
            2,
            "groups/2/merge_requests",
            {"per_page": 1},
        ),
    ],
)
async def test_group_probe_calls_build_their_own_endpoint(
    client: GitLabClient,
    method: str,
    argument: int,
    path: str,
    params: dict[str, Any] | None,
) -> None:
    with patch.object(
        client.rest._client, "request", AsyncMock(return_value=response(200, []))
    ) as request:
        await getattr(client, method)(argument)

    assert (
        request.call_args.kwargs["url"] == f"https://gitlab.example.com/api/v4/{path}"
    )
    assert request.call_args.kwargs["params"] == params
    assert request.call_args.kwargs["extensions"] == {SKIP_RETRY_EXTENSION_KEY: True}
