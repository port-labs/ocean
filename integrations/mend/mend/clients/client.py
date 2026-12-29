from typing import Any
from collections.abc import AsyncGenerator

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.helpers.async_client import OceanAsyncClient

from mend.auth.authenticator import MendAuthenticator
from mend.auth.retry_transport import MendRetryTransport
from mend.utils import IgnoredError

PAGE_SIZE = 100


class MendClient:
    _DEFAULT_IGNORED_ERRORS = [
        IgnoredError(
            status=403, message="Forbidden — insufficient permissions", type="FORBIDDEN"
        ),
        IgnoredError(status=404, message="Resource not found"),
    ]

    def __init__(self, base_url: str, authenticator: MendAuthenticator) -> None:
        self.base_url = base_url.rstrip("/")
        self.authenticator = authenticator
        self.org_uuid = authenticator.org_uuid
        self._http_client: httpx.AsyncClient = OceanAsyncClient(
            MendRetryTransport,
            transport_kwargs={"token_refresher": authenticator.get_auth_headers},
            timeout=ocean.config.client_timeout,
        )

    @property
    async def auth_headers(self) -> dict[str, str]:
        return await self.authenticator.get_auth_headers()

    def _should_ignore_error(
        self,
        error: httpx.HTTPStatusError,
        resource: str,
        ignored_errors: list[IgnoredError] | None = None,
    ) -> bool:
        all_errors = (ignored_errors or []) + self._DEFAULT_IGNORED_ERRORS
        status_code = error.response.status_code
        for ie in all_errors:
            if str(status_code) == str(ie.status):
                logger.warning(f"Ignoring {status_code} at {resource}: {ie.message}")
                return True
        return False

    async def send_api_request(
        self,
        endpoint: str,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
        ignored_errors: list[IgnoredError] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{endpoint}"
        try:
            logger.debug(f"Making {method} request to {url}")
            response = await self._http_client.request(
                method=method,
                url=url,
                params=params,
                json=json_data,
                headers=await self.auth_headers,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            if self._should_ignore_error(e, url, ignored_errors):
                return {}
            logger.error(
                f"HTTP {e.response.status_code} for {method} {url}: {e.response.text}"
            )
            raise
        except httpx.HTTPError as e:
            logger.error(f"HTTP error during {method} {url}: {e}")
            raise

    async def send_cursor_paginated_request(
        self,
        endpoint: str,
        method: str = "GET",
        json_data: dict[str, Any] | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        cursor: int | None = None

        while True:
            params: dict[str, Any] = {"limit": PAGE_SIZE}
            if cursor is not None:
                params["cursor"] = cursor

            try:
                response = await self.send_api_request(
                    endpoint,
                    method=method,
                    params=params,
                    json_data=json_data,
                )
            except Exception as e:
                logger.error(f"Error in cursor paginated request to {endpoint}: {e}")
                raise

            if not response:
                break

            items: list[dict[str, Any]] = response.get("response", [])
            if not items:
                break

            yield items

            additional_data = response.get("additionalData", {})
            if not additional_data.get("next"):
                break

            cursor = additional_data.get("cursor")
            if cursor is None:
                break
