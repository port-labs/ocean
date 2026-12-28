"""Tests for AbstractGithubExecutor rate limit checking."""

import time
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from github.actions.abstract_github_executor import (
    MIN_REMAINING_RATE_LIMIT_FOR_ACTIONS,
    AbstractGithubExecutor,
)
from github.actions.external_custom_properties.abstract_executor import (
    AbstractExternalCustomPropertiesExecutor,
)
from github.clients.auth.personal_access_token_authenticator import (
    PersonalTokenAuthenticator,
)
from github.clients.rate_limiter.utils import RateLimitInfo
from github.clients.http.rest_client import GithubRestClient
from port_ocean.core.models import IntegrationRun
from port_ocean.exceptions.identity_propagation import UserAuthRequiredError
from port_ocean.identity_propagation.user_token import set_user_token


class StubGithubExecutor(AbstractGithubExecutor):
    ACTION_NAME = "stub"

    async def execute(self, run: IntegrationRun) -> None:
        pass


class StubExternalCustomPropertiesExecutor(AbstractExternalCustomPropertiesExecutor):
    ACTION_NAME = "stub_external_custom_properties"

    async def execute(self, run: IntegrationRun) -> None:
        pass


def make_client(remaining: int, seconds_until_reset: float) -> MagicMock:
    client = MagicMock(spec=GithubRestClient)
    client.get_rate_limit_status.return_value = RateLimitInfo(
        remaining=remaining,
        limit=5000,
        reset_time=int(time.time()) + int(seconds_until_reset),
    )
    rate_limiter = MagicMock()
    rate_limiter.is_close_to_rate_limit.return_value = (
        remaining < MIN_REMAINING_RATE_LIMIT_FOR_ACTIONS
    )
    rate_limiter.seconds_until_rate_limit_reset.return_value = seconds_until_reset
    client.rate_limiter = rate_limiter
    return client


def make_run() -> MagicMock:
    run = MagicMock(spec=IntegrationRun)
    run.execution_properties = {"org": "test-org"}
    return run


class TestAbstractGithubExecutorClientSelection:
    @pytest.mark.asyncio
    async def test_prefers_user_token_when_present(self) -> None:
        app_client = MagicMock(spec=GithubRestClient)
        executor = StubGithubExecutor()
        run = make_run()

        with (
            patch(
                "github.actions.abstract_github_executor.resolve_user_token",
                new=AsyncMock(return_value="gho_user"),
            ),
            patch(
                "github.actions.abstract_github_executor.create_github_client_for_org",
                new=AsyncMock(return_value=app_client),
            ) as create_app_client,
            patch(
                "github.actions.abstract_github_executor.PersonalTokenAuthenticator"
            ) as personal_auth,
            patch(
                "github.actions.abstract_github_executor.GithubRestClient"
            ) as rest_client_cls,
            patch("github.actions.abstract_github_executor.ocean") as mock_ocean,
        ):
            mock_ocean.integration_config = {"github_host": "https://api.github.com"}
            user_client = MagicMock(spec=GithubRestClient)
            rest_client_cls.return_value = user_client

            client = await executor._rest_client_for_org(run, "test-org")

        assert client is user_client
        personal_auth.assert_called_once_with("gho_user", "test-org")
        rest_client_cls.assert_called_once_with(
            github_host="https://api.github.com",
            authenticator=personal_auth.return_value,
            centralized_rate_limit=False,
        )
        create_app_client.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_external_custom_properties_always_use_app_client(
        self,
    ) -> None:
        app_client = MagicMock(spec=GithubRestClient)
        executor = StubExternalCustomPropertiesExecutor()
        run = make_run()

        with (
            patch(
                "github.actions.abstract_github_executor.resolve_user_token",
                new=AsyncMock(return_value="gho_user"),
            ) as resolve_token,
            patch(
                "github.actions.external_custom_properties.abstract_executor.create_github_client_for_org",
                new=AsyncMock(return_value=app_client),
            ) as create_app_client,
        ):
            client = await executor._rest_client_for_org(run, "test-org")

        assert client is app_client
        create_app_client.assert_awaited_once_with("test-org")
        resolve_token.assert_not_awaited()


class TestAbstractGithubExecutorRateLimits:
    @pytest.mark.asyncio
    async def test_is_close_to_rate_limit_returns_true_when_below_threshold(
        self,
    ) -> None:
        client = make_client(MIN_REMAINING_RATE_LIMIT_FOR_ACTIONS - 1, 30)
        executor = StubGithubExecutor()
        run = make_run()

        with patch(
            "github.actions.abstract_github_executor.create_github_client_for_org",
            new=AsyncMock(return_value=client),
        ):
            assert await executor.is_close_to_rate_limit(run) is True

    @pytest.mark.asyncio
    async def test_is_close_to_rate_limit_returns_false_when_above_threshold(
        self,
    ) -> None:
        client = make_client(MIN_REMAINING_RATE_LIMIT_FOR_ACTIONS, 30)
        executor = StubGithubExecutor()
        run = make_run()

        with patch(
            "github.actions.abstract_github_executor.create_github_client_for_org",
            new=AsyncMock(return_value=client),
        ):
            assert await executor.is_close_to_rate_limit(run) is False

    @pytest.mark.asyncio
    async def test_is_close_to_rate_limit_returns_false_when_no_rate_info(
        self,
    ) -> None:
        client = MagicMock(spec=GithubRestClient)
        client.rate_limiter = MagicMock()
        client.rate_limiter.is_close_to_rate_limit.return_value = False
        executor = StubGithubExecutor()
        run = make_run()

        with patch(
            "github.actions.abstract_github_executor.create_github_client_for_org",
            new=AsyncMock(return_value=client),
        ):
            assert await executor.is_close_to_rate_limit(run) is False

    @pytest.mark.asyncio
    async def test_get_remaining_seconds_returns_seconds_until_reset(
        self,
    ) -> None:
        client = make_client(100, 42.0)
        executor = StubGithubExecutor()
        run = make_run()

        with patch(
            "github.actions.abstract_github_executor.create_github_client_for_org",
            new=AsyncMock(return_value=client),
        ):
            assert await executor.get_remaining_seconds_until_rate_limit(run) == 42.0

    @pytest.mark.asyncio
    async def test_get_remaining_seconds_returns_zero_when_no_rate_info(
        self,
    ) -> None:
        client = MagicMock(spec=GithubRestClient)
        client.rate_limiter = MagicMock()
        client.rate_limiter.seconds_until_rate_limit_reset.return_value = 0.0
        executor = StubGithubExecutor()
        run = make_run()

        with patch(
            "github.actions.abstract_github_executor.create_github_client_for_org",
            new=AsyncMock(return_value=client),
        ):
            assert await executor.get_remaining_seconds_until_rate_limit(run) == 0.0


@pytest.mark.asyncio
async def test_rejected_user_token_requires_user_auth() -> None:
    set_user_token("user-token")
    rest_client = GithubRestClient(
        github_host="https://api.github.com",
        authenticator=PersonalTokenAuthenticator("user-token", "test-org"),
        centralized_rate_limit=False,
    )

    with (
        patch.object(
            httpx.AsyncHTTPTransport,
            "handle_async_request",
            AsyncMock(return_value=httpx.Response(401)),
        ),
        pytest.raises(UserAuthRequiredError),
    ):
        await rest_client.make_request(f"{rest_client.base_url}/user")
