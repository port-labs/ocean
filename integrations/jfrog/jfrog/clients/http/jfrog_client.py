import asyncio
from collections.abc import AsyncGenerator
from typing import Any

import httpx
from httpx import HTTPStatusError
from loguru import logger
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.utils import http_async_client

from jfrog.helpers.constants import (
    AQL_MAX_LENGTH,
    AQL_PAGE_SIZE,
    AQL_TIMEOUT,
    DEFAULT_TIMEOUT,
    MAX_CONCURRENT_REQUESTS,
    XRAY_PAGE_SIZE,
)
from jfrog.helpers.exceptions import (
    JFrogApiError,
    JFrogAuthenticationError,
    JFrogPermissionError,
)
from jfrog.helpers.utils import IgnoredError

AQL_ENDPOINT = "artifactory/api/search/aql"


class JFrogClient:
    """HTTP client for the JFrog Platform.

    One access token covers every service: Artifactory (``artifactory/api``),
    Access (``access/api``), Xray (``xray/api``) and the Event Service
    (``event/api``). Requests go through Ocean's shared ``OceanAsyncClient``,
    which retries transient failures (429, 5xx, connection errors).
    """

    def __init__(self, base_url: str, access_token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._access_token = access_token
        self._http_client: OceanAsyncClient = http_async_client  # type: ignore[assignment]
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    def _headers(self, content_type: str = "application/json") -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json",
            "Content-Type": content_type,
        }

    async def send_api_request(
        self,
        endpoint: str,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        json_data: Any = None,
        content: str | None = None,
        content_type: str = "application/json",
        timeout: int = DEFAULT_TIMEOUT,
        ignored_errors: list[IgnoredError] | None = None,
    ) -> Any:
        """Send one request and return the parsed JSON body (None when empty,
        or when the status is in ``ignored_errors``)."""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        try:
            async with self._semaphore:
                response = await self._http_client.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json_data,
                    content=content,
                    headers=self._headers(content_type),
                    timeout=timeout,
                )
            response.raise_for_status()
        except HTTPStatusError as error:
            status = error.response.status_code
            for ignored in ignored_errors or []:
                if ignored.status == status:
                    logger.warning(f"{ignored.message} ({method} {endpoint})")
                    return None
            if status == 401:
                raise JFrogAuthenticationError(
                    "JFrog rejected the access token (HTTP 401). Check jfrogAccessToken.",
                    status_code=status,
                ) from error
            if status == 403:
                raise JFrogPermissionError(method, endpoint) from error
            raise JFrogApiError(
                f"JFrog {method} '{endpoint}' failed with HTTP {status}: "
                f"{error.response.text[:300]}",
                status_code=status,
            ) from error
        except httpx.HTTPError as error:
            logger.error(f"HTTP error calling JFrog {method} {url}: {error}")
            raise

        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            # A few endpoints (e.g. deletes) answer with plain text or nothing.
            return None

    async def send_paginated_request(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        page_size: int = XRAY_PAGE_SIZE,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Page a list endpoint that takes ``num_of_rows`` and ``offset`` and
        answers ``{"data": [...], "offset": <next>}``, with ``-1`` on the
        last page (Xray's list endpoints)."""
        offset = 0
        while True:
            response = await self.send_api_request(
                endpoint,
                params={**(params or {}), "num_of_rows": page_size, "offset": offset},
            )
            page = (response or {}).get("data") or []
            if page:
                yield page
            next_offset = (response or {}).get("offset", -1)
            if next_offset in (-1, None) or next_offset <= offset:
                return
            offset = next_offset

    async def run_aql(self, query: str) -> list[dict[str, Any]]:
        """Run one AQL query. AQL takes the query as text/plain."""
        if len(query) >= AQL_MAX_LENGTH:
            raise JFrogApiError(
                f"AQL query is {len(query)} characters; Artifactory accepts "
                f"fewer than {AQL_MAX_LENGTH}."
            )
        response = await self.send_api_request(
            AQL_ENDPOINT,
            method="POST",
            content=query,
            content_type="text/plain",
            timeout=AQL_TIMEOUT,
        )
        return (response or {}).get("results", [])

    async def paginate_aql(
        self, query: str, page_size: int = AQL_PAGE_SIZE
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Page an AQL query with offset/limit until a short page.

        Only page domains whose rows are self-contained (``items.find``
        without ``.include("property.*")``, ``properties.find``). AQL applies
        limit/offset to joined rows, so paging a query that includes
        properties drops some of them. The query must carry a ``.sort(...)``
        on fields that order rows uniquely, so pages are stable.
        """
        offset = 0
        while True:
            page = await self.run_aql(f"{query}.offset({offset}).limit({page_size})")
            if page:
                yield page
            if len(page) < page_size:
                return
            offset += page_size
