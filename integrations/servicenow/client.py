from typing import Any
from collections.abc import AsyncGenerator

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY, RetryConfig

from auth.abstract_authenticator import AbstractServiceNowAuthenticator
from rate_limit_wrapper import ServiceNowRateLimitWrapper, centralized_rate_limit_pool
from rate_limiter import LIMIT_RESET_HEADER, RETRY_AFTER_HEADER, ServiceNowRateLimiter
from retry_transport import ServiceNowRetryTransport

PAGE_SIZE = 100
SERVICE_NOW_RETRY_MAX_BACKOFF_SECONDS = 1800
SERVICE_NOW_RETRY_BASE_DELAY_SECONDS = 60


class ServicenowClient:
    def __init__(
        self,
        servicenow_url: str,
        authenticator: AbstractServiceNowAuthenticator,
    ):
        self.servicenow_url = servicenow_url
        self.table_base_url = f"{self.servicenow_url}/api/now/table"
        self.authenticator = authenticator
        self._rate_limiter = ServiceNowRateLimitWrapper(
            ServiceNowRateLimiter(),
            pool=centralized_rate_limit_pool(servicenow_url),
        )
        self._retry_config = RetryConfig(
            retry_after_headers=[RETRY_AFTER_HEADER, LIMIT_RESET_HEADER],
            max_backoff_wait=SERVICE_NOW_RETRY_MAX_BACKOFF_SECONDS,
            base_delay=SERVICE_NOW_RETRY_BASE_DELAY_SECONDS,
            rate_limiter=self._rate_limiter,
        )
        self.http_client = OceanAsyncClient(
            transport_class=ServiceNowRetryTransport,
            transport_kwargs={"auth_header_refresher": self.authenticator.get_headers},
            retry_config=self._retry_config,
            timeout=ocean.config.client_timeout,
        )

    async def _ensure_auth_headers(self) -> None:
        """Update HTTP client headers with current authentication."""
        headers = await self.authenticator.get_headers()
        self.http_client.headers.update(headers)

    async def make_request(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        method: str = "GET",
        json_data: dict[str, Any] | None = None,
    ) -> httpx.Response | None:
        response = None
        try:
            async with self._rate_limiter:
                await self._ensure_auth_headers()
                response = await self.http_client.request(
                    url=url,
                    params=params,
                    method=method,
                    json=json_data,
                )
                response.raise_for_status()
                return response
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                logger.error(f"HTTP error occurred while fetching record: {str(e)}")
                return None
            logger.error(f"HTTP error with status code: {e.response.status_code}")
            raise
        except httpx.HTTPError as e:
            logger.error(
                f"HTTP error occurred while fetching Servicenow data: {str(e)}"
            )
            raise
        finally:
            # The retry transport records retryable methods on every attempt.
            if (
                response is not None
                and method not in self._retry_config.retryable_methods
            ):
                await self._rate_limiter.record_rate_limit_response(response)

    async def send_probe_request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Send one test-connection request and return the response as-is.

        Resync uses ``make_request``, which retries and turns a 404 into ``None``.
        A probe needs the status code itself. It does not use the rate limiter:
        a 429 must not start the Retry-After or 1800s cooldown, or the next
        probe call would sleep inside the limiter instead of failing fast.
        """
        await self._ensure_auth_headers()
        return await self.http_client.request(
            method=method,
            url=url,
            params=params,
            json=json_data,
            extensions={SKIP_RETRY_EXTENSION_KEY: True},
        )

    async def get_record_by_sys_id(
        self, table_name: str, sys_id: str
    ) -> dict[str, Any] | None:
        url = f"{self.table_base_url}/{table_name}/{sys_id}"
        response = await self.make_request(url)
        if not response:
            return None
        result = response.json()["result"]
        if not result:
            return None
        return result

    async def get_paginated_resource(
        self, resource_kind: str, api_query_params: dict[str, Any] | None = None
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        await self._ensure_auth_headers()

        safe_params = (api_query_params or {}).copy()
        user_query = safe_params.pop("sysparm_query", "")
        default_ordering = "ORDERBYDESCsys_created_on"
        enhanced_query = (
            f"{user_query}^{default_ordering}" if user_query else default_ordering
        )

        params: dict[str, Any] | None = {
            "sysparm_limit": PAGE_SIZE,
            "sysparm_query": enhanced_query,
            **safe_params,
        }
        logger.info(
            f"Fetching Servicenow data for resource: {resource_kind} with request params: {params}"
        )
        url = f"{self.table_base_url}/{resource_kind}"

        while url:
            response = await self.make_request(url, params=params)
            if not response:
                break
            records = response.json()["result"]

            yield records

            url = self.extract_next_link(response.headers.get("Link", ""))
            params = None

    async def sanity_check(self) -> None:
        await self._ensure_auth_headers()
        try:
            response = await self.make_request(
                f"{self.table_base_url}/sys_user?sysparm_limit=1"
            )
            if not response:
                raise httpx.HTTPError("Servicenow sanity check failed")
            logger.info("Servicenow sanity check passed")
            logger.info(
                f"Retrieved sample Servicenow user with first name: {response.json()['result'][0].get('first_name')}"
            )
        except httpx.HTTPStatusError as e:
            logger.error(
                "Servicenow failed connectivity check because of HTTP error: "
                f"{e.response.status_code}"
            )
            raise
        except httpx.HTTPError:
            logger.exception(
                "Integration failed to connect to Servicenow instance as part of sanity check due to HTTP error"
            )
            raise

    def extract_next_link(self, link_header: str) -> str:
        """
        Extracts the 'next' link from the Link header.
        """
        links = [link.strip() for link in link_header.split(",")]
        for link in links:
            if 'rel="next"' in link:
                return link.split(";")[0].strip("<>")
        return ""
