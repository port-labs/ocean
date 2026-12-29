from collections.abc import AsyncGenerator
from typing import Any, Literal

import asyncio

import httpx
from aiolimiter import AsyncLimiter
from loguru import logger
from port_ocean.clients.auth.oauth_client import OAuthClient
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.utils import http_async_client
from pydantic import BaseModel

from notion.clients.models import NotionListResponse
from notion.helpers.constants import (
    MAX_CONCURRENT_REQUESTS,
    NOTION_VERSION,
    NOTION_VERSION_HEADER,
    PAGE_SIZE,
    REQUESTS_PER_SECOND,
)
from notion.helpers.exceptions import (
    IncompleteResultError,
    ListingNotFoundError,
    MissingCapabilityError,
)

Method = Literal["GET", "POST"]


class NotionClient(OAuthClient):
    """Transport for the Notion REST API: auth, versioning, pacing, paging, errors.

    It knows nothing about pages or databases; exporters pass the endpoints.

    Installed through Port's Notion OAuth app, Port refreshes the access token
    and writes it to Ocean's token file without restarting, so each request
    reads the current token from there.
    """

    def __init__(self, base_url: str, token: str) -> None:
        super().__init__()
        self.base_url = base_url.rstrip("/")
        self._token = token
        # Ocean's shared client retries 429s (honouring Retry-After) and 5xx.
        self._http_client: OceanAsyncClient = http_async_client  # type: ignore[assignment]
        # Notion's documented average for most plans; requests over it get 429.
        self._rate_limiter = AsyncLimiter(REQUESTS_PER_SECOND, 1)
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    @property
    def _current_token(self) -> str:
        if self.is_oauth_enabled():
            try:
                return self.external_access_token
            except ValueError:
                logger.warning(
                    "No OAuth access token file yet; using the configured notionToken"
                )
        return self._token

    def refresh_request_auth_creds(self, request: httpx.Request) -> httpx.Request:
        """Before Ocean retries a request, swap in the latest refreshed token."""
        request.headers["Authorization"] = f"Bearer {self._current_token}"
        return request

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._current_token}",
            NOTION_VERSION_HEADER: NOTION_VERSION,
            "Accept": "application/json",
        }

    async def send_api_request(
        self,
        endpoint: str,
        method: Method = "GET",
        params: dict[str, str] | None = None,
        json: BaseModel | None = None,
        capability: str | None = None,
    ) -> dict[str, Any]:
        """Send one request. A 404 returns ``{}``: the object is gone or not shared.

        ``capability`` names the integration capability the endpoint needs, so a
        403 tells the user exactly what to turn on.
        """
        body = json.model_dump(exclude_none=True) if json is not None else None
        return await self._send(endpoint, method, params, body, capability)

    async def _send(
        self,
        endpoint: str,
        method: Method,
        params: dict[str, Any] | None,
        body: dict[str, Any] | None,
        capability: str | None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        async with self._semaphore, self._rate_limiter:
            response = await self._http_client.request(
                method, url, params=params, json=body, headers=self._headers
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
            logger.error(f"Notion request {method} {endpoint} failed with {status}")
            raise
        return response.json()

    async def send_paginated_request(
        self,
        endpoint: str,
        method: Method = "GET",
        params: dict[str, str] | None = None,
        json: BaseModel | None = None,
        capability: str | None = None,
        missing_ok: bool = False,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yield each page of ``results``, following ``next_cursor``.

        GET endpoints take the cursor in the query string, POST endpoints in the
        body, as the Notion pagination docs describe. A page Notion marks
        incomplete raises :class:`IncompleteResultError`.

        A 404 raises :class:`ListingNotFoundError`, because an empty listing would
        let Ocean delete everything it held. ``missing_ok`` is for listings under
        one object, such as a page's comments, where the object being gone means
        there's nothing to list.
        """
        base_body = json.model_dump(exclude_none=True) if json is not None else {}
        cursor: str | None = None
        while True:
            paging: dict[str, Any] = {"page_size": PAGE_SIZE}
            if cursor:
                paging["start_cursor"] = cursor
            if method == "GET":
                response = await self._send(
                    endpoint, "GET", {**(params or {}), **paging}, None, capability
                )
            else:
                response = await self._send(
                    endpoint, "POST", params, {**base_body, **paging}, capability
                )
            if not response:
                if missing_ok:
                    return
                raise ListingNotFoundError(endpoint)
            page = NotionListResponse.model_validate(response)
            if page.is_incomplete:
                raise IncompleteResultError(
                    endpoint,
                    (
                        page.request_status.incomplete_reason
                        if page.request_status
                        else None
                    ),
                )
            if page.results:
                yield page.results
            cursor = page.next_cursor
            if not page.has_more or not cursor:
                return
