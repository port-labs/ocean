from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import urlparse

import httpx
from loguru import logger
from pydantic import ValidationError

from litellm.clients.auth.bearer_authenticator import BearerAuthenticator
from litellm.clients.http.models import LiteLLMPage, LiteLLMRequest
from litellm.helpers.exceptions import (
    InvalidTokenError,
    LitellmConfigError,
    LitellmRequestError,
    LitellmResponseError,
    MissingScopeError,
)
from port_ocean.utils import http_async_client

READINESS_ENDPOINT = "health/readiness"
# /health/readiness accepts any token, so the token is checked on a route that
# any valid master or virtual key can call.
TOKEN_CHECK_ENDPOINT = "v1/models"


class LiteLLMClient:
    def __init__(self, base_url: str, authenticator: BearerAuthenticator) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise LitellmConfigError(
                "litellmHostUrl must be an http or https URL with a host. "
                "Set it to the LiteLLM proxy root, for example http://localhost:4000."
            )
        self._base_url = base_url.rstrip("/")
        self._origin = (parsed.scheme, parsed.netloc)
        self._authenticator = authenticator

    @property
    def base_url(self) -> str:
        return self._base_url

    async def check_connection(self) -> None:
        """Fail unless the proxy is up and accepts litellmAccessToken."""
        await self.send_api_request(READINESS_ENDPOINT)
        await self.send_api_request(TOKEN_CHECK_ENDPOINT)

    async def send_api_request(
        self,
        endpoint: str,
        params: dict[str, str | int | float | bool] | None = None,
        method: str = "GET",
        json_data: dict[str, Any] | None = None,
    ) -> Any:
        request = LiteLLMRequest(method=method, params=params, body=json_data)
        try:
            response = await http_async_client.request(
                method=request.method,
                url=self._url(endpoint),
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
            if status == 401:
                raise InvalidTokenError(endpoint) from error
            if status == 403:
                raise MissingScopeError(endpoint) from error
            raise
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError as error:
            content_type = response.headers.get("content-type", "unknown")
            logger.error(
                "LiteLLM returned a body that is not JSON: method={} endpoint={} status={} content_type={}",
                request.method,
                endpoint,
                response.status_code,
                content_type,
            )
            raise LitellmResponseError(
                f"LiteLLM returned a {content_type} body from {endpoint} instead of JSON. "
                "Check that litellmHostUrl points at the proxy root, not the UI or a "
                "reverse proxy page."
            ) from error

    async def send_paginated_request(
        self,
        endpoint: str,
        params: dict[str, str | int | float | bool] | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yield one batch per page.

        Array routes such as GET /v1/agents are one page. Envelope routes such as
        GET /v1/skills continue while ``has_more`` is true, by following
        ``next_page``. When ``has_more`` is true and there is no new ``next_page``,
        the sync fails instead of returning a partial list, because Ocean would
        delete the entities it did not see. LiteLLM 1.113.1 sends
        ``next_page: null`` on skills, so callers must request a page size that
        holds every item.
        """
        payload = await self.send_api_request(endpoint, params=params)
        seen: set[str] = set()
        while True:
            page = self._read_page(payload, endpoint)
            if page.data:
                yield page.data
            if not page.has_more:
                return
            if not page.next_page or page.next_page in seen:
                raise LitellmResponseError(
                    f"LiteLLM reported more results from {endpoint} but gave no new "
                    "next_page to follow. Raise the page size for this kind so one "
                    "page holds every item."
                )
            seen.add(page.next_page)
            payload = await self.send_api_request(page.next_page)

    def _url(self, endpoint: str) -> str:
        parsed = urlparse(endpoint)
        if not parsed.scheme:
            return f"{self._base_url}/{endpoint.lstrip('/')}"
        if (parsed.scheme, parsed.netloc) != self._origin:
            raise LitellmRequestError(
                "Refusing a LiteLLM request whose URL is not on the configured litellmHostUrl."
            )
        return endpoint

    @staticmethod
    def _read_page(payload: Any, endpoint: str) -> LiteLLMPage:
        if isinstance(payload, list):
            payload = {"data": payload}
        try:
            return LiteLLMPage.model_validate(payload)
        except ValidationError as error:
            raise LitellmResponseError(
                f"LiteLLM returned a list from {endpoint} that is neither a JSON array "
                "nor a data, has_more, and next_page page. Check the proxy version "
                "and the endpoint."
            ) from error
