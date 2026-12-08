from collections.abc import AsyncGenerator
from typing import Any

from port_ocean.utils import http_async_client

from azure_integration.copilot_studio.clients.auth.token_provider import (
    AzureTokenProvider,
)
from azure_integration.copilot_studio.helpers.constants import ERROR_BODY_LIMIT
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError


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
            next_link = payload.get("@odata.nextLink") or payload.get("nextLink")
            url = next_link if isinstance(next_link, str) and next_link else None
            # nextLink already carries the query string.
            request_params = None
