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
        timeout: float | None = None,
    ) -> Any:
        """Send one request. `timeout` replaces the client timeout for this call."""
        request = LiteLLMRequest(method=method, params=params, body=json_data)
        extra: dict[str, Any] = {} if timeout is None else {"timeout": timeout}
        try:
            response = await http_async_client.request(
                method=request.method,
                url=f"{self._base_url}/{endpoint.lstrip('/')}",
                params=request.params,
                json=request.body,
                headers=await self._authenticator.get_headers(),
                **extra,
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

    async def send_list_request(
        self,
        endpoint: str,
        params: dict[str, str | int | float | bool] | None = None,
    ) -> list[dict[str, Any]]:
        """Return every item of a list route in one request.

        Array routes such as GET /v1/agents return the full list. Envelope routes
        such as GET /v1/skills return ``{"data", "has_more", ...}``. LiteLLM
        1.113.1 never sends a usable cursor (``next_page`` is always null and
        ``after_id`` is ignored), so ``has_more`` is the only signal: when it is
        true the list is incomplete and the sync fails, because Ocean would
        delete the entities it did not see. Callers request a page size that
        holds every item.
        """
        payload = await self.send_api_request(endpoint, params=params)
        if isinstance(payload, list):
            payload = {"data": payload}
        try:
            page = LiteLLMPage.model_validate(payload)
        except ValidationError as error:
            raise LitellmResponseError(
                f"LiteLLM returned a list from {endpoint} that is neither a JSON array "
                "nor a data and has_more object. Check the proxy version and the "
                "endpoint."
            ) from error
        if page.has_more:
            raise LitellmResponseError(
                f"LiteLLM reported more results from {endpoint} than one page holds "
                "and cannot page further. Raise the page size for this kind so one "
                "page holds every item."
            )
        return page.data
