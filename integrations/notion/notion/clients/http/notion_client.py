from collections.abc import AsyncGenerator
from typing import Any, Literal

import httpx
from loguru import logger
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.utils import http_async_client

from notion.clients.rate_limiter import NotionRateLimiter
from notion.helpers.constants import (
    MAX_CONCURRENT_REQUESTS,
    NOTION_VERSION,
    NOTION_VERSION_HEADER,
    PAGE_SIZE,
    REQUESTS_PER_SECOND,
)
from notion.helpers.exceptions import MissingCapabilityError

Method = Literal["GET", "POST"]


class NotionClient:
    """Transport for the Notion REST API: auth, versioning, pacing, paging, errors.

    It knows nothing about pages or databases; exporters pass the endpoints.
    """

    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._token = token
        # Ocean's shared client retries 429s (honouring Retry-After) and 5xx.
        self._http_client: OceanAsyncClient = http_async_client  # type: ignore[assignment]
        self._limiter = NotionRateLimiter(REQUESTS_PER_SECOND, MAX_CONCURRENT_REQUESTS)

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            NOTION_VERSION_HEADER: NOTION_VERSION,
            "Accept": "application/json",
        }

    async def send_api_request(
        self,
        endpoint: str,
        method: Method = "GET",
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        capability: str | None = None,
    ) -> dict[str, Any]:
        """Send one request. A 404 returns ``{}``: the object is gone or not shared.

        ``capability`` names the integration capability the endpoint needs, so a
        403 tells the user exactly what to turn on.
        """
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        async with self._limiter:
            response = await self._http_client.request(
                method, url, params=params, json=json, headers=self._headers
            )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            if status == 404:
                logger.warning(
                    f"Notion returned 404 for {endpoint}: the object was deleted or "
                    "isn't shared with the integration"
                )
                return {}
            if status == 403:
                raise MissingCapabilityError(endpoint, capability) from error
            logger.error(
                f"Notion request {method} {endpoint} failed with {status}: "
                f"{error.response.text}"
            )
            raise
        return response.json()

    async def send_paginated_request(
        self,
        endpoint: str,
        method: Method = "GET",
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        capability: str | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yield each page of ``results``, following ``next_cursor``.

        GET endpoints take the cursor in the query string, POST endpoints in the
        body, as the Notion pagination docs describe.
        """
        cursor: str | None = None
        while True:
            paging: dict[str, Any] = {"page_size": PAGE_SIZE}
            if cursor:
                paging["start_cursor"] = cursor
            if method == "GET":
                response = await self.send_api_request(
                    endpoint,
                    params={**(params or {}), **paging},
                    capability=capability,
                )
            else:
                response = await self.send_api_request(
                    endpoint,
                    method="POST",
                    params=params,
                    json={**(json or {}), **paging},
                    capability=capability,
                )
            results = response.get("results") or []
            if results:
                yield results
            cursor = response.get("next_cursor")
            if not response.get("has_more") or not cursor:
                return
