import httpx
from typing import Any
from collections.abc import AsyncGenerator
from loguru import logger
from enum import StrEnum
import asyncio
from port_ocean.utils.cache import cache_iterator_result
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.helpers.retry import RetryConfig
from port_ocean.utils.async_iterators import stream_async_iterators_tasks
from port_ocean.context.ocean import ocean
from rate_limit_wrapper import LaunchDarklyRateLimitWrapper, centralized_rate_limit_pool
from rate_limiter import LaunchDarklyRateLimiter

PAGE_SIZE = 100


class ObjectKind(StrEnum):
    PROJECT = "project"
    AUDITLOG = "auditlog"
    FEATURE_FLAG = "flag"
    ENVIRONMENT = "environment"
    FEATURE_FLAG_STATUS = "flag-status"


class LaunchDarklyClient:
    def __init__(
        self, api_token: str, launchdarkly_url: str, webhook_secret: str | None = None
    ):
        self.api_url = f"{launchdarkly_url}/api/v2"
        self.api_token = api_token
        self._rate_limiter = LaunchDarklyRateLimitWrapper(
            LaunchDarklyRateLimiter(),
            pool=centralized_rate_limit_pool(launchdarkly_url),
        )
        self._retry_config = RetryConfig(
            retry_after_headers=["X-Ratelimit-Reset", "Retry-After"],
            rate_limiter=self._rate_limiter,
        )
        self.http_client = OceanAsyncClient(retry_config=self._retry_config)
        self.http_client.headers.update(self.api_auth_header)
        self.webhook_secret = webhook_secret

    @property
    def api_auth_header(self) -> dict[str, Any]:
        return {
            "Authorization": f"{self.api_token}",
            "Content-Type": "application/json",
        }

    @classmethod
    def create_from_ocean_configuration(cls) -> "LaunchDarklyClient":
        logger.info(f"Initializing LaunchDarklyClient {ocean.integration_config}")
        return LaunchDarklyClient(
            launchdarkly_url=ocean.integration_config["launchdarkly_host"],
            api_token=ocean.integration_config["launchdarkly_token"],
            webhook_secret=ocean.integration_config["webhook_secret"],
        )

    async def get_paginated_resource(
        self,
        kind: str,
        resource_path: str | None = None,
        page_size: int = PAGE_SIZE,
        query_params: dict[str, Any] | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Fetch and paginate through resources from a LaunchDarkly API endpoint.
        Docs: https://launchdarkly.com/docs/guides/api/api-migration-guide#working-with-paginated-endpoints
        """
        kind = f"{kind}s" if not kind.endswith("s") else f"{kind}es"

        url = kind if not resource_path else f"{kind}/{resource_path}"
        url = url.replace("auditlogs", ObjectKind.AUDITLOG)
        params: dict[str, Any] | None = {"limit": page_size, **(query_params or {})}

        while url:
            try:
                logger.debug(f"Fetching {kind} from LaunchDarkly: {url}")
                response = await self.send_api_request(
                    endpoint=url, query_params=params
                )
                if not response:
                    break
                items = response.get("items", [])
                logger.info(f"Received batch with {len(items)} items")
                yield items

                if next_link := response.get("_links", {}).get("next"):
                    url = next_link["href"]
                    logger.debug(f"Fetching next page of {kind}: {url}")
                    params = None
                else:
                    total_count = response.get("totalCount", len(items))
                    logger.info(
                        f"Successfully fetched all {total_count} {kind} from LaunchDarkly."
                    )
                    break

            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP error with status code: {e.response.status_code}")
                raise
            except httpx.HTTPError as e:
                logger.error(
                    f"HTTP error occurred while fetching {kind} from LaunchDarkly: {e}"
                )
                raise

    async def send_api_request(
        self,
        endpoint: str,
        method: str = "GET",
        query_params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | list[Any] | None = None,
    ) -> dict[str, Any]:
        try:
            async with self._rate_limiter:
                endpoint = endpoint.replace("/api/v2/", "")
                url = f"{self.api_url}/{endpoint}"
                logger.debug(
                    f"URL: {url}, Method: {method}, Params: {query_params}, Body: {json_data}"
                )
                response = await self.http_client.request(
                    method=method,
                    url=url,
                    params=query_params,
                    json=json_data,
                )
                response.raise_for_status()
                return response.json()

        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error on {endpoint}: {e.response.status_code}")
            raise
        except httpx.HTTPError as e:
            logger.error(f"HTTP error on {endpoint}: {str(e)}")
            raise
        finally:
            # The retry transport records retryable methods on every attempt.
            if (
                "response" in locals()
                and response
                and method not in self._retry_config.retryable_methods
            ):
                await self._rate_limiter.record_rate_limit_response(response)

    @cache_iterator_result()
    async def get_paginated_projects(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for projects in self.get_paginated_resource(ObjectKind.PROJECT):
            logger.info(f"Retrieved {len(projects)} projects from launchdarkly")
            yield projects

    @cache_iterator_result()
    async def get_paginated_environments(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for projects in self.get_paginated_projects():
            tasks = [
                self.fetch_environments_for_project(project) for project in projects
            ]
            environments = await asyncio.gather(*tasks)
            for environment_batch in environments:
                yield environment_batch

    async def fetch_environments_for_project(
        self, project: dict[str, Any]
    ) -> list[dict[str, Any]]:
        environments = []
        async for environment_batch in self.get_paginated_resource(
            ObjectKind.PROJECT,
            resource_path=f'{project["key"]}/{ObjectKind.ENVIRONMENT}s',
        ):
            updated_batch = [
                {**environment, "__projectKey": project["key"]}
                for environment in environment_batch
            ]
            environments.extend(updated_batch)
        return environments

    async def get_feature_flag_status(
        self, projectKey: str, featureFlagKey: str
    ) -> dict[str, Any]:
        endpoint = f"flag-status/{projectKey}/{featureFlagKey}"
        feature_flag_status = await self.send_api_request(endpoint)
        return feature_flag_status

    async def get_paginated_feature_flag_statuses(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for environments in self.get_paginated_environments():
            tasks = [
                self.fetch_statuses_from_environment(environment)
                for environment in environments
            ]
            async for resource_groups_batch in stream_async_iterators_tasks(*tasks):
                yield resource_groups_batch

    async def fetch_statuses_from_environment(
        self, environment: dict[str, Any]
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        resource = f"{environment['__projectKey']}/{environment['key']}"
        async for statuses in self.get_paginated_resource(
            kind=ObjectKind.FEATURE_FLAG_STATUS, resource_path=resource
        ):
            updated_batch = [
                {
                    **status,
                    "__environmentKey": environment["key"],
                    "__projectKey": environment["__projectKey"],
                }
                for status in statuses
            ]
            yield updated_batch

    async def get_paginated_feature_flags(
        self, include_environment_config: bool = False
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for projects in self.get_paginated_projects():
            if include_environment_config:
                # With the full per-environment configuration every flag is much
                # larger, so yield page by page instead of collecting whole projects.
                for project in projects:
                    async for flags_batch in self.stream_feature_flags_for_project(
                        project, include_environment_config=True
                    ):
                        yield flags_batch
                continue

            tasks = [
                self.fetch_feature_flags_for_project(project) for project in projects
            ]

            feature_flags_batches = await asyncio.gather(*tasks)
            for feature_flags in feature_flags_batches:
                yield feature_flags

    async def _get_environment_keys(self, project: dict[str, Any]) -> list[str]:
        """Environment keys of a project, from the environments already fetched (cached) for the resync."""
        environment_keys: list[str] = []
        async for environments in self.get_paginated_environments():
            environment_keys.extend(
                environment["key"]
                for environment in environments
                if environment.get("__projectKey") == project["key"]
            )
        return environment_keys

    async def _get_environment_config_params(
        self, project: dict[str, Any]
    ) -> dict[str, Any] | None:
        """
        Query parameters that make LaunchDarkly return the full per-environment
        configuration (rules, targets, prerequisites, ...) of every flag.
        Docs: https://launchdarkly.com/docs/api/feature-flags/list-feature-flags#parameter-summary
        """
        environment_keys = await self._get_environment_keys(project)
        if not environment_keys:
            logger.warning(
                f"Project {project['key']} has no environments, "
                "fetching its flags without environment configuration"
            )
            return None
        logger.info(
            f"Fetching flags of project {project['key']} with the configuration "
            f"of {len(environment_keys)} environments"
        )
        # summary=0 (not False): LaunchDarkly expects the numeric form, and a list
        # value is sent by httpx as repeated env=<key> parameters.
        return {"summary": 0, "env": environment_keys}

    async def stream_feature_flags_for_project(
        self, project: dict[str, Any], include_environment_config: bool = False
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        query_params = (
            await self._get_environment_config_params(project)
            if include_environment_config
            else None
        )
        async for flags_batch in self.get_paginated_resource(
            ObjectKind.FEATURE_FLAG,
            resource_path=project["key"],
            query_params=query_params,
        ):
            yield [{**flag, "__projectKey": project["key"]} for flag in flags_batch]

    async def fetch_feature_flags_for_project(
        self, project: dict[str, Any], include_environment_config: bool = False
    ) -> list[dict[str, Any]]:
        feature_flags: list[dict[str, Any]] = []
        async for flags_batch in self.stream_feature_flags_for_project(
            project, include_environment_config=include_environment_config
        ):
            feature_flags.extend(flags_batch)
        return feature_flags

    async def patch_webhook(self, webhook_id: str, webhook_secret: str) -> None:
        """Patch a webhook to add a secret."""

        patch_data = [{"op": "replace", "path": "/secret", "value": webhook_secret}]

        logger.info(f"Patching webhook {webhook_id} to add secret")
        await self.send_api_request(
            endpoint=f"webhooks/{webhook_id}", method="PATCH", json_data=patch_data
        )
        logger.info(f"Successfully patched webhook {webhook_id} with secret")

    async def create_launchdarkly_webhook(self, base_url: str) -> None:
        """Create or update a webxhook in LaunchDarkly."""
        webhook_target_url = f"{base_url}/integration/webhook"
        logger.info(f"Checking for existing webhook at {webhook_target_url}")

        notifications_response = await self.send_api_request(endpoint="webhooks")
        existing_configs = notifications_response.get("items", [])

        existing_webhook = next(
            (
                config
                for config in existing_configs
                if config["url"] == webhook_target_url
            ),
            None,
        )

        if not existing_webhook:
            logger.info("Creating new webhook")
            webhook_body = {
                "url": webhook_target_url,
                "description": "Port Integration Webhook",
                "sign": bool(self.webhook_secret),
                "secret": self.webhook_secret,
            }
            await self.send_api_request(
                endpoint="webhooks", method="POST", json_data=webhook_body
            )
            logger.info("Successfully created new webhook")
            return

        logger.info(f"Found existing webhook with ID: {existing_webhook['_id']}")

        if self.webhook_secret and not existing_webhook.get("secret"):
            logger.info("Existing webhook has no secret, adding one")
            await self.patch_webhook(existing_webhook["_id"], self.webhook_secret)
            return

        logger.info("Webhook already exists with appropriate configuration")
