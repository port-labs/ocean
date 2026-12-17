import re
from typing import Any
from collections.abc import AsyncGenerator

import httpx

from github.clients.http.base_client import AbstractGithubClient
from github.helpers.utils import IgnoredError
from github.clients.rate_limiter.utils import GitHubRateLimiterConfig
from loguru import logger

PAGE_SIZE = 100


class GithubRestClient(AbstractGithubClient):
    """REST API implementation of GitHub client."""

    NEXT_PATTERN = re.compile(r'<([^>]+)>; rel="next"')
    _rest_client: httpx.AsyncClient | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._rest_client is None:
            self._rest_client = self.authenticator._make_client(
                rate_limiter=self._rate_limiter,
            )
        return self._rest_client

    @property
    def base_url(self) -> str:
        return self.github_host.rstrip("/")

    @property
    def rate_limiter_config(self) -> GitHubRateLimiterConfig:
        return GitHubRateLimiterConfig(
            api_type="rest",
            max_concurrent=10,
        )

    def _get_next_link(self, link_header: str) -> str | None:
        """
        Extracts the URL from the 'next' link in a GitHub Link header.
        """
        match = self.NEXT_PATTERN.search(link_header)
        return match.group(1) if match else None

    async def send_paginated_request(
        self,
        resource: str,
        params: dict[str, Any] | None = None,
        method: str = "GET",
        ignored_errors: list[IgnoredError] | None = None,
        ignore_default_errors: bool = True,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Handle GitHub's pagination for API requests.

        With ``ignore_default_errors=False`` a 403 or 404 raises instead of ending
        the pagination early, for callers that must not mistake it for no data.
        """
        if params is None:
            params = {}

        params["per_page"] = PAGE_SIZE

        logger.info(f"Starting pagination for {method} {resource}")

        while True:
            response = await self.make_request(
                resource,
                method=method,
                params=params,
                ignored_errors=ignored_errors,
                ignore_default_errors=ignore_default_errors,
            )

            if not response or not (items := response.json()):
                break

            yield items

            if not (link_header := response.headers.get("Link")) or not (
                next_resource := self._get_next_link(link_header)
            ):
                break
            params = None
            resource = next_resource
