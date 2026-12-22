from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import urlsplit

from port_ocean.utils import http_async_client

from azure_integration.copilot_studio.clients.auth.token_provider import (
    AzureTokenProvider,
)
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError

# Cap error bodies so logs stay readable when the API returns a large payload.
ERROR_BODY_LIMIT = 500
# Lowercased pagination keys; casing differs between Microsoft APIs (`@odata.nextLink`, `@odata.nextlink`, `nextLink`).
NEXT_LINK_KEYS = frozenset({"@odata.nextlink", "nextlink"})


class CopilotStudioHttpClient:
    """Transport-generic REST client for one API base URL and token scope.

    Used for both the Power Platform API and per-environment Dataverse Web API.
    Paginates OData-style responses (`value` + `@odata.nextLink` / `nextLink`).
    """

    def __init__(
        self,
        base_url: str,
        scope: str,
        token_provider: AzureTokenProvider,
        default_headers: dict[str, str] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.scope = scope
        self._token_provider = token_provider
        self._default_headers = default_headers or {}
        self._http = http_async_client

    def build_url(self, path: str) -> str:
        if path.startswith("https://"):
            return path
        return f"{self.base_url}/{path.lstrip('/')}"

    def _is_same_host(self, url: str) -> bool:
        return urlsplit(url).netloc.lower() == urlsplit(self.base_url).netloc.lower()

    @staticmethod
    def _extract_next_link(payload: dict[str, Any]) -> str | None:
        """First non-empty string under any known next-link key, matched case-insensitively."""
        return next(
            (
                value
                for key, value in payload.items()
                if key.lower() in NEXT_LINK_KEYS and isinstance(value, str) and value
            ),
            None,
        )

    async def send_api_request(
        self,
        path: str,
        *,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Accept": "application/json",
            **self._default_headers,
            **await self._token_provider.authorization_headers(self.scope),
            **(extra_headers or {}),
        }
        response = await self._http.request(
            method, self.build_url(path), params=params, json=json_body, headers=headers
        )
        if response.is_error:
            detail = response.text[:ERROR_BODY_LIMIT] or response.reason_phrase
            raise CopilotStudioApiError(
                f"{method} {self.build_url(path)} failed with {response.status_code}: {detail}",
                status_code=response.status_code,
            )
        if not response.content:
            return {}
        payload = response.json()
        return payload if isinstance(payload, dict) else {"value": payload}

    async def send_paginated_request(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        url: str | None = path
        request_params = params
        while url:
            payload = await self.send_api_request(
                url, params=request_params, extra_headers=extra_headers
            )
            items = [i for i in payload.get("value", []) if isinstance(i, dict)]
            if items:
                yield items
            url = self._extract_next_link(payload)
            if url and not self._is_same_host(self.build_url(url)):
                # Never send our bearer token to a host other than the one we are configured for.
                raise CopilotStudioApiError(
                    f"Refusing to follow nextLink to a different host: {url}"
                )
            # nextLink already carries the query string.
            request_params = None
