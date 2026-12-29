from typing import Any

import httpx
from loguru import logger

from port_ocean.context.ocean import ocean
from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY, RetryConfig
from port_ocean.helpers.async_client import OceanAsyncClient
from gitlab.clients.auth_client import AuthClient
from gitlab.clients.rate_limiter import (
    GitLabRateLimiter,
    GitLabRateLimiterConfig,
    GitLabRateLimitWrapper,
    get_rate_limit_pool_name,
)

MAX_BACKOFF_WAIT_IN_SECONDS = 1800


class HTTPBaseClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        endpoint: str,
        *,
        centralized_rate_limit: bool = True,
    ):
        self.token = token
        self._rate_limiter = GitLabRateLimitWrapper(
            GitLabRateLimiter(GitLabRateLimiterConfig()),
            pool=get_rate_limit_pool_name(base_url),
            redis_enabled=centralized_rate_limit,
        )
        self._client = OceanAsyncClient(
            retry_config=RetryConfig(
                max_backoff_wait=MAX_BACKOFF_WAIT_IN_SECONDS,
                additional_retry_status_codes=[500],
                rate_limiter=self._rate_limiter,
            ),
            timeout=ocean.config.client_timeout,
        )
        self.base_url = f"{base_url}/{endpoint.strip('/')}"
        self._auth_client = AuthClient(self.token)

    def is_close_to_rate_limit(self) -> bool:
        return self._rate_limiter.is_close_to_rate_limit()

    def seconds_until_rate_limit_reset(self) -> float:
        return self._rate_limiter.seconds_until_rate_limit_reset()

    @property
    def _headers(self) -> dict[str, str]:
        return self._auth_client.get_headers()

    async def _refresh_token(self) -> bool:
        """Attempt to refresh the token. Returns True if successful, False otherwise."""
        try:
            new_token = self._auth_client.get_refreshed_token()
            self.token = new_token
            self._auth_client.token = new_token
            return True
        except ValueError as e:
            logger.bind(error=str(e)).warning("External token is missing.")
            return False

    async def send_api_request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        retry: bool = True,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{path}"
        extra: dict[str, Any] = (
            {} if retry else {"extensions": {SKIP_RETRY_EXTENSION_KEY: True}}
        )

        async with self._rate_limiter:
            logger.info(f"Sending {method} request to {url}")
            response: httpx.Response | None = None
            try:
                response = await self._client.request(
                    method=method,
                    url=url,
                    headers=self._headers,
                    params=params,
                    json=data,
                    **extra,
                )
                response.raise_for_status()
                return response.json()

            except httpx.HTTPStatusError as e:
                response = e.response
                result = await self._handle_status_code_error(
                    method, path, url, params, data, e
                )
                if result is not None:
                    return result
                raise
            except httpx.HTTPError as e:
                logger.error(f"HTTP error for {method} request to {path}: {e}")
                raise
            finally:
                if response is not None:
                    await self._rate_limiter.record_rate_limit_response(
                        response, context=url
                    )

    async def send_probe_request(
        self, path: str, params: dict[str, Any] | None = None
    ) -> Any:
        """GET used by the test connection probe.

        Unlike ``send_api_request`` it is never retried, does not refresh the token
        and raises on every error status: that method turns a GET 403 or 404 into
        ``{}``, which would make missing access look like "no data".
        """
        url = f"{self.base_url}/{path}"

        async with self._rate_limiter:
            logger.info(f"Sending probe GET request to {url}")
            response: httpx.Response | None = None
            try:
                response = await self._client.request(
                    method="GET",
                    url=url,
                    headers=self._headers,
                    params=params,
                    extensions={SKIP_RETRY_EXTENSION_KEY: True},
                )
                response.raise_for_status()
                return response.json()
            finally:
                if response is not None:
                    await self._rate_limiter.record_rate_limit_response(
                        response, context=url
                    )

    async def _handle_status_code_error(
        self,
        method: str,
        path: str,
        url: str,
        params: dict[str, Any] | None,
        data: dict[str, Any] | None,
        e: httpx.HTTPStatusError,
    ) -> dict[str, Any] | None:
        status_code = e.response.status_code
        if status_code == 401:
            # Try to refresh token and retry the request
            if await self._refresh_token():
                try:
                    response = await self._client.request(
                        method=method,
                        url=url,
                        headers=self._headers,
                        params=params,
                        json=data,
                    )
                    response.raise_for_status()
                    return response.json()
                except httpx.HTTPStatusError:
                    # If retry also fails, fall through to original error handling
                    pass
            return None
        if status_code in (403, 404):
            logger.warning(
                f"Resource access error at {url} (status {status_code}): {e.response.text}"
            )
            # For read operations an empty dict signals "skip this resource".
            # For write operations (POST, PATCH, PUT, DELETE) we must re-raise so
            # the caller can surface the real permission/not-found error.
            if method.upper() == "GET":
                return {}
            return None
        logger.error(f"HTTP status error for {method} request to {path}: {e}")
        return None
