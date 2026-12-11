from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import urlparse

import httpx
from loguru import logger
from pydantic import ValidationError

from litellm.clients.auth.abstract_authenticator import AbstractAuthenticator
from litellm.clients.http.models import LiteLLMPage, LiteLLMRequest
from litellm.helpers.exceptions import (
    LitellmConfigError,
    LitellmIncompletePageError,
    LitellmRequestError,
    LitellmResponseError,
    MissingScopeError,
)
from litellm.helpers.utils import IgnoredError
from port_ocean.utils import http_async_client


class LiteLLMClient:
    """Transport client for one LiteLLM proxy. It does not know about catalog kinds."""

    def __init__(self, base_url: str, authenticator: AbstractAuthenticator) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise LitellmConfigError(
                "litellmHostUrl must be an http or https URL with a host. "
                "Set it to the LiteLLM proxy root, for example http://localhost:4000."
            )
        self._base_url = base_url.rstrip("/")
        self._authenticator = authenticator

    @property
    def base_url(self) -> str:
        return self._base_url

    async def send_api_request(
        self,
        endpoint: str,
        params: dict[str, str | int | float | bool] | None = None,
        method: str = "GET",
        json_data: dict[str, Any] | None = None,
        ignored_errors: list[IgnoredError] | None = None,
    ) -> Any:
        request = LiteLLMRequest(method=method, params=params, body=json_data)
        url = self._url(endpoint)
        try:
            response = await http_async_client.request(
                method=request.method,
                url=url,
                params=request.params,
                json=request.body,
                headers=await self._authenticator.get_headers(),
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            logger.error(
                "LiteLLM request failed: method={} endpoint={} status={}",
                request.method,
                endpoint,
                status,
            )
            if self._is_ignored(status, ignored_errors):
                logger.warning(
                    "Ignoring LiteLLM response: method={} endpoint={} status={}",
                    request.method,
                    endpoint,
                    status,
                )
                return {}
            if status == 403:
                raise MissingScopeError(endpoint) from error
            raise
        if not response.content:
            return {}
        return response.json()

    @staticmethod
    def _is_ignored(status: int, ignored_errors: list[IgnoredError] | None) -> bool:
        return any(ignored.status == status for ignored in ignored_errors or [])

    async def send_paginated_request(
        self,
        endpoint: str,
        params: dict[str, str | int | float | bool] | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yield one batch per page.

        Agents and MCP servers return a JSON array, so there is a single page.
        Skills return ``{"data", "has_more", "next_page"}``. A further page is
        requested only when ``next_page`` is an http(s) URL on this proxy.
        ``has_more`` without a usable cursor raises, because returning the short
        page would let a resync delete the records that were never fetched.
        ``after_id`` is not used: on the LiteLLM-hosted skill provider it repeats
        the same page.
        """
        next_endpoint: str | None = None
        seen: set[str] = set()
        while True:
            if next_endpoint is None:
                payload = await self.send_api_request(endpoint, params=params)
                page_endpoint = endpoint
            else:
                payload = await self.send_api_request(next_endpoint)
                page_endpoint = next_endpoint
            page = self._read_page(payload, page_endpoint)
            if page is None:
                return
            cursor = page.next_page
            followed = self._cursor_endpoint(cursor) if cursor else None
            if page.has_more and (not cursor or cursor in seen or followed is None):
                raise LitellmIncompletePageError(page_endpoint)
            if not page.data:
                return
            yield page.data
            if followed is None:
                return
            seen.add(cursor or "")
            next_endpoint = followed

    def _url(self, endpoint: str) -> str:
        if endpoint.startswith("http://") or endpoint.startswith("https://"):
            if self._cursor_endpoint(endpoint) is None:
                raise LitellmRequestError(
                    "Refusing a LiteLLM request whose URL is not on the configured litellmHostUrl."
                )
            return endpoint
        return f"{self._base_url}/{endpoint.lstrip('/')}"

    def _cursor_endpoint(self, cursor: str) -> str | None:
        parsed = urlparse(cursor)
        base = urlparse(self._base_url)
        if parsed.scheme not in {"http", "https"} or parsed.netloc != base.netloc:
            return None
        if parsed.scheme != base.scheme:
            return None
        return cursor

    @staticmethod
    def _read_page(payload: Any, endpoint: str) -> LiteLLMPage | None:
        if isinstance(payload, list):
            return LiteLLMPage(
                data=[item for item in payload if isinstance(item, dict)]
            )
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            return None
        cleaned = {
            "data": [item for item in payload["data"] if isinstance(item, dict)],
            "has_more": payload.get("has_more", False),
            "next_page": payload.get("next_page"),
        }
        try:
            return LiteLLMPage.model_validate(cleaned)
        except ValidationError as error:
            raise LitellmResponseError(endpoint) from error
