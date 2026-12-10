from typing import Optional, Type

from github.clients.auth.personal_access_token_authenticator import (
    PersonalTokenAuthenticator,
)
from github.clients.client_factory import create_github_client_for_org
from github.clients.http.rest_client import GithubRestClient
from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun
from port_ocean.identity_propagation.token_exchanger import resolve_user_token

MIN_REMAINING_RATE_LIMIT_FOR_ACTIONS = 20


class AbstractGithubExecutor(AbstractExecutor):
    WEBHOOK_PROCESSOR_CLASS: Optional[Type[AbstractWebhookProcessor]] = None

    async def _get_rest_client(self, run: IntegrationRun) -> GithubRestClient:
        organization = run.execution_properties.get("org")
        if not isinstance(organization, str):
            raise InvalidActionParametersError("org is required")
        return await self._rest_client_for_org(run, organization)

    async def _rest_client_for_org(
        self, run: IntegrationRun, organization: str
    ) -> GithubRestClient:
        user_token = await resolve_user_token(run)
        if not user_token:
            return await create_github_client_for_org(organization)
        return GithubRestClient(
            github_host=str(ocean.integration_config["github_host"]),
            authenticator=PersonalTokenAuthenticator(user_token, organization),
            # The user's quota is not the installation quota. Stay on the local
            # limiter so this token does not write the integration's Redis pool.
            centralized_rate_limit=False,
        )

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        org = run.execution_properties.get("org")
        repo = run.execution_properties.get("repo")
        if not isinstance(org, str) or not isinstance(repo, str):
            return None
        return f"{org}/{repo}"

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        client = await self._get_rest_client(run)
        return client.rate_limiter.is_close_to_rate_limit()

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        client = await self._get_rest_client(run)
        return client.rate_limiter.seconds_until_rate_limit_reset()
