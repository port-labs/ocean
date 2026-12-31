import asyncio
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, Literal
from collections.abc import AsyncGenerator, Sequence
from itertools import batched

import httpx
from loguru import logger
from consts import ALL_EVENTS
from kinds import Kinds
from clients.incremental import (
    CHANGE_FEED_OVERLAP,
    SINGLE_RESOURCE_KEYS,
    LIST_ONLY_FILTERS,
    PagerDutyChangeFeedTooLargeError,
    PagerDutyChangeFeedUnavailableError,
    build_single_incident_params,
    get_incident_ids_changed_between,
    get_resource_ids_changed_between,
    incident_matches_query_params,
    resource_matches_list_filters,
)
from integration import (
    PagerdutyEscalationPolicyAPIQueryParams,
    PagerdutyIncidentAPIQueryParams,
    PagerdutyScheduleAPIQueryParams,
    PagerdutyShiftScheduleAPIQueryParams,
    PagerdutyServiceAPIQueryParams,
)
from port_ocean.clients.auth.oauth_client import OAuthClient
from port_ocean.context.ocean import ocean
from port_ocean.context.event import event
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY, RetryConfig

from port_ocean.utils.relative_time import days_ago, to_rfc3339
from clients.shift_schedules import (
    SHIFT_SCHEDULES_AUDIT_TYPE,
    SHIFT_SCHEDULES_ENDPOINT,
    SHIFT_SCHEDULES_KEY,
    normalize_shift_schedule,
)
from clients.rate_limiter import (
    PagerDutyDailyRateLimitExceededError,
    PagerDutyRateLimiter,
    RateLimitInfo,
    daily_quota_exhausted,
)
from clients.rate_limit_wrapper import MINUTE_POOL, PagerDutyRateLimitWrapper
from clients.retry_transport import PagerDutyRetryTransport

USER_KEY = "users"

MAX_CONCURRENT_REQUESTS = 10
PAGE_SIZE = 100
OAUTH_TOKEN_PREFIX = "pd"
# Pagerduty classic pagination can only retrieve 10k resources. learn more: https://developer.pagerduty.com/docs/pagination
MAX_PAGERDUTY_RESOURCES = 10_000

# Changed resources are fetched, and yielded, this many at a time.
CHANGED_RESOURCES_FETCH_BATCH_SIZE = 100


class PagerDutyEndpointNotFoundError(Exception):
    """A list endpoint returned 404: the configured API URL isn't PagerDuty's."""


class PagerDutyClient(OAuthClient):
    def __init__(self, token: str, api_url: str, app_host: str | None):
        super().__init__()
        self.token = token
        self.api_url = api_url
        self.app_host = app_host
        limiter = PagerDutyRateLimiter(max_concurrent=MAX_CONCURRENT_REQUESTS)
        self._rate_limiter = PagerDutyRateLimitWrapper(limiter, pool=MINUTE_POOL)
        self.http_client = OceanAsyncClient(
            transport_class=PagerDutyRetryTransport,
            transport_kwargs={"rate_limiter": limiter},
            retry_config=RetryConfig(
                additional_retry_status_codes=[HTTPStatus.INTERNAL_SERVER_ERROR],
                retry_after_headers=[
                    "ratelimit-reset",
                ],
                rate_limiter=self._rate_limiter,
            ),
            timeout=ocean.config.client_timeout,
        )
        self.http_client.headers.update(self.headers)

    @classmethod
    def from_ocean_configuration(cls) -> "PagerDutyClient":
        return cls(
            ocean.integration_config["token"],
            ocean.integration_config["api_url"],
            ocean.app.base_url,
        )

    def _get_auth_header(self, token: str) -> str:
        if token.startswith(OAUTH_TOKEN_PREFIX):
            return f"Bearer {token}"
        return f"Token token={token}"

    def refresh_request_auth_creds(self, request: httpx.Request) -> httpx.Request:
        try:
            auth_token = self.external_access_token
        except ValueError:
            auth_token = self.token
        request.headers["Authorization"] = self._get_auth_header(auth_token)
        return request

    @property
    def headers(self) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        headers["Authorization"] = self._get_auth_header(self.token)
        if self.token.startswith(OAUTH_TOKEN_PREFIX):
            headers["Accept"] = "application/vnd.pagerduty+json;version=2"
        return headers

    async def paginate_request_to_pager_duty(
        self,
        resource: str,
        params: dict[str, Any] | None = None,
        response_key: str | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        offset = 0
        has_more_data = True

        while has_more_data:
            logger.debug(
                f"Fetching data for {resource} with offset: {offset} limit: {PAGE_SIZE} and params: {params}"
            )
            try:
                data = await self.send_api_request(
                    endpoint=resource,
                    query_params={
                        "offset": offset,
                        "limit": PAGE_SIZE,
                        **(params or {}),
                    },
                )
                # `send_api_request` turns a 404 into `{}`. Ending the list there
                # would pass an incomplete one off as the whole.
                if not data:
                    raise PagerDutyEndpointNotFoundError(
                        f"{resource} answered 404 at offset {offset}"
                    )
                yield data[response_key or resource]

                has_more_data = data["more"]
                if has_more_data:
                    offset += data["limit"]

                if (offset + PAGE_SIZE) > MAX_PAGERDUTY_RESOURCES:
                    logger.warning(
                        f"Reached max pagerduty limit of {MAX_PAGERDUTY_RESOURCES} for {resource}"
                    )
                    break

            except httpx.HTTPStatusError as e:
                logger.error(
                    f"Got {e.response.status_code} status code while fetching paginated data: {str(e)}"
                )
                raise
            except httpx.HTTPError as e:
                logger.error(
                    f"Got an HTTP error while fetching paginated data for {resource}: {str(e)}"
                )
                raise

    async def paginate_incidents(
        self,
        query_params: PagerdutyIncidentAPIQueryParams | None,
        changed_since: datetime | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        changed_ids = None
        if changed_since is not None:
            try:
                changed_ids = await get_incident_ids_changed_between(
                    self,
                    changed_since - CHANGE_FEED_OVERLAP,
                    datetime.now(UTC),
                    PAGE_SIZE,
                    MAX_PAGERDUTY_RESOURCES,
                )
            except (
                PagerDutyChangeFeedTooLargeError,
                PagerDutyChangeFeedUnavailableError,
                httpx.HTTPError,
            ) as err:
                logger.warning(
                    f"Could not read the change feed since {changed_since}, "
                    f"listing every incident instead: {err}"
                )

        if changed_ids is None:
            async for incidents in self.paginate_request_to_pager_duty(
                resource=Kinds.INCIDENTS,
                params=(
                    query_params.generate_request_params() if query_params else None
                ),
            ):
                yield incidents
            return

        logger.info(
            f"{len(changed_ids)} incidents created or updated since {changed_since}"
        )
        for batch in batched(changed_ids, CHANGED_RESOURCES_FETCH_BATCH_SIZE):
            incidents = await self._get_incidents_by_id(
                batch, query_params or PagerdutyIncidentAPIQueryParams()
            )
            if incidents:
                yield incidents

    async def _get_incidents_by_id(
        self, incident_ids: Sequence[str], query_params: PagerdutyIncidentAPIQueryParams
    ) -> list[dict[str, Any]]:
        """The incidents behind `incident_ids` that still exist and match `query_params`."""
        single_params = build_single_incident_params(query_params)
        responses = await asyncio.gather(
            *(
                self.get_single_resource(Kinds.INCIDENTS, incident_id, single_params)
                for incident_id in incident_ids
            )
        )
        incidents = []
        for incident_id, response in zip(incident_ids, responses):
            # A deleted incident answers 404, which comes back as an empty body.
            if not (incident := response.get("incident")):
                logger.warning(
                    f"Skipping incident {incident_id}, it no longer exists in PagerDuty"
                )
            elif incident_matches_query_params(incident, query_params):
                incidents.append(incident)
        return incidents

    async def paginate_audited_resource(
        self,
        resource: str,
        query_params: (
            PagerdutyScheduleAPIQueryParams
            | PagerdutyServiceAPIQueryParams
            | PagerdutyEscalationPolicyAPIQueryParams
            | None
        ),
        changed_since: datetime | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        request_params = (
            query_params.generate_request_params() if query_params else None
        )
        changed_ids = await self._get_changed_ids(resource, changed_since)

        if changed_ids is None:
            async for resources in self.paginate_request_to_pager_duty(
                resource=resource, params=request_params
            ):
                yield resources
            return

        logger.info(
            f"{len(changed_ids)} {resource} created or updated since {changed_since}"
        )
        single_params = {
            key: value
            for key, value in (request_params or {}).items()
            if key not in LIST_ONLY_FILTERS
        }
        for batch in batched(changed_ids, CHANGED_RESOURCES_FETCH_BATCH_SIZE):
            responses = await asyncio.gather(
                *(
                    self.get_single_resource(resource, resource_id, single_params)
                    for resource_id in batch
                )
            )
            resources = []
            for resource_id, response in zip(batch, responses):
                # A deleted resource answers 404, which comes back as an empty body.
                if found := response.get(SINGLE_RESOURCE_KEYS[resource]):
                    if resource_matches_list_filters(found, request_params):
                        resources.append(found)
                else:
                    logger.warning(
                        f"Skipping {resource} {resource_id}, it no longer exists in PagerDuty"
                    )
            if resources:
                yield resources

    async def _get_changed_ids(
        self, audit_type: str, changed_since: datetime | None
    ) -> list[str] | None:
        """Ids changed since the cursor, or `None` when everything should be listed."""
        if changed_since is None:
            return None
        try:
            return await get_resource_ids_changed_between(
                self,
                audit_type,
                changed_since - CHANGE_FEED_OVERLAP,
                datetime.now(UTC),
                PAGE_SIZE,
            )
        except PagerDutyChangeFeedTooLargeError as err:
            # Other failures end the run so the cursor stays put. An oversized
            # window only grows, so listing everything is the way out.
            logger.warning(
                f"Could not read the audit trail since {changed_since}, "
                f"listing every {audit_type} instead: {err}"
            )
            return None

    async def paginate_shift_schedules(
        self,
        query_params: PagerdutyShiftScheduleAPIQueryParams | None,
        changed_since: datetime | None = None,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Shift-based schedules, which the classic `/schedules` API cannot list or fetch."""
        shift_params = query_params.generate_request_params() if query_params else {}
        shift_params["include[]"] = sorted(
            {*shift_params.get("include[]", []), "users"}
        )
        changed_ids = await self._get_changed_ids(
            SHIFT_SCHEDULES_AUDIT_TYPE, changed_since
        )
        if changed_ids is None:
            changed_ids = [
                schedule["id"]
                async for schedules in self.paginate_request_to_pager_duty(
                    resource=SHIFT_SCHEDULES_ENDPOINT,
                    response_key=SHIFT_SCHEDULES_KEY,
                )
                for schedule in schedules
            ]
        else:
            logger.info(
                f"{len(changed_ids)} shift-based schedules created or updated since {changed_since}"
            )

        for batch in batched(changed_ids, CHANGED_RESOURCES_FETCH_BATCH_SIZE):
            responses = await asyncio.gather(
                *(
                    self.get_single_resource(
                        SHIFT_SCHEDULES_ENDPOINT, schedule_id, shift_params
                    )
                    for schedule_id in batch
                )
            )
            schedules = []
            for schedule_id, response in zip(batch, responses):
                if schedule := normalize_shift_schedule(response):
                    schedules.append(schedule)
                else:
                    logger.warning(
                        f"Skipping shift-based schedule {schedule_id}, it no longer exists in PagerDuty"
                    )
            if schedules:
                yield schedules

    async def get_single_resource(
        self,
        object_type: str,
        identifier: str,
        query_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            data = await self.send_api_request(
                endpoint=f"{object_type}/{identifier}",
                method="GET",
                query_params=query_params,
            )
            return data
        except (httpx.HTTPStatusError, httpx.HTTPError) as e:
            logger.error(
                f"Error fetching data for {object_type} with identifier {identifier}: {e}"
            )
            raise

    async def create_webhooks_if_not_exists(self) -> None:
        if not self.app_host:
            logger.warning(
                "No app host provided, skipping webhook creation. "
                "Without setting up the webhook, the integration will not export live changes from PagerDuty"
            )
            return

        invoke_url = f"{self.app_host}/integration/webhook"
        async for subscriptions in self.paginate_request_to_pager_duty(
            resource="webhook_subscriptions"
        ):
            for webhook in subscriptions:
                if webhook["delivery_method"]["url"] == invoke_url:
                    return

        body = {
            "webhook_subscription": {
                "delivery_method": {
                    "type": "http_delivery_method",
                    "url": invoke_url,
                },
                "description": "Port Ocean Integration",
                "events": ALL_EVENTS,
                "filter": {"type": "account_reference"},
                "type": "webhook_subscription",
            }
        }

        try:
            await self.send_api_request(
                endpoint="webhook_subscriptions", method="POST", json_data=body
            )
        except (httpx.HTTPStatusError, httpx.HTTPError) as e:
            logger.error(f"Error creating webhook subscription: {e}")

    async def get_oncall_user(
        self, *escalation_policy_ids: str
    ) -> list[dict[str, Any]]:
        logger.info(
            f"Fetching who is oncall for escalation poilices: {','.join(escalation_policy_ids)}"
        )
        params = {
            "escalation_policy_ids[]": escalation_policy_ids,
            "include[]": "users",
        }
        oncalls = []

        async for oncall_batch in self.paginate_request_to_pager_duty(
            resource="oncalls", params=params
        ):
            logger.info(f"Received oncalls with batch size {len(oncall_batch)}")
            oncalls.extend(oncall_batch)

        return oncalls

    async def update_oncall_users(
        self, services: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        services_names = [service["name"] for service in services]
        logger.info(
            f"Fetching and matching who is on-call for {len(services)} services: {services_names}"
        )
        oncall_users = await self.get_oncall_user(
            *[service["escalation_policy"]["id"] for service in services]
        )

        for service in services:
            escalation_policy_id = service["escalation_policy"]["id"]

            service["__oncall_user"] = [
                user
                for user in oncall_users
                if user["escalation_policy"]["id"] == escalation_policy_id
            ]
        return services

    async def get_incident_analytics(self, incident_id: str) -> dict[str, Any]:
        logger.info(f"Fetching analytics for incident: {incident_id}")

        try:
            data = await self.send_api_request(
                endpoint=f"analytics/raw/incidents/{incident_id}", method="GET"
            )
            return data
        except (httpx.HTTPStatusError, httpx.HTTPError) as e:
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 404:
                logger.debug(
                    f"Incident {incident_id} analytics data was not found, skipping..."
                )
                return {}
            else:
                logger.error(f"Error fetching incident analytics data: {e}")
                return {}

    async def paginate_cursor_request(
        self, endpoint: str, json_data: dict[str, Any], method: str = "POST"
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        starting_after = None
        page = 1

        while True:
            request_data = {**json_data, "starting_after": starting_after}

            data = await self.send_api_request(
                endpoint=endpoint,
                method=method,
                json_data=request_data,
                extensions={"retryable": True},
            )

            yield data["data"]

            if not data.get("more", False):
                break

            starting_after = data.get("last")
            if not starting_after:
                break

            page += 1

    async def get_incident_analytics_by_services(
        self, service_ids: list[str]
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        logger.info(f"Fetching analytics for services: {service_ids} for period")

        request_data = {
            "filters": {"service_ids": service_ids},
            "limit": 100,
        }

        async for analytics in self.paginate_cursor_request(
            endpoint="analytics/raw/incidents", json_data=request_data
        ):
            yield analytics

    async def get_service_analytics(
        self, service_ids: list[str], months_period: int = 3
    ) -> list[dict[str, Any]]:
        logger.info(
            f"Fetching analytics for {len(service_ids)} services: {service_ids}"
        )
        body = {
            "filters": {
                "service_ids": service_ids,
                "created_at_start": to_rfc3339(days_ago(30 * months_period)),
                "created_at_end": to_rfc3339(days_ago(0)),
            }
        }

        try:
            response = await self.send_api_request(
                "analytics/metrics/incidents/services",
                method="POST",
                json_data=body,
                extensions={"retryable": True},
            )
            logger.info(f"Successfully fetched analytics for services: {service_ids}")
            return response.get("data", []) if response.get("data") else []

        except (httpx.HTTPStatusError, httpx.HTTPError) as e:
            logger.error(f"Error fetching analytics for services {service_ids}: {e}")
            raise

    async def create_incident(
        self,
        *,
        service_id: str,
        title: str,
        from_email: str,
        details: str | None = None,
        urgency: str | None = None,
        incident_key: str | None = None,
        escalation_policy_id: str | None = None,
    ) -> dict[str, Any]:
        incident: dict[str, Any] = {
            "type": "incident",
            "title": title,
            "service": {"id": service_id, "type": "service_reference"},
        }

        if details:
            incident["body"] = {"type": "incident_body", "details": details}
        if urgency:
            incident["urgency"] = urgency
        if incident_key:
            incident["incident_key"] = incident_key
        if escalation_policy_id:
            incident["escalation_policy"] = {
                "id": escalation_policy_id,
                "type": "escalation_policy_reference",
            }

        response = await self.send_api_request(
            endpoint="incidents",
            method="POST",
            json_data={"incident": incident},
            headers={"From": from_email},
        )
        return response["incident"]

    async def update_incident(
        self,
        *,
        incident_id: str,
        status: Literal["acknowledged", "resolved"],
        from_email: str,
    ) -> dict[str, Any]:
        incident: dict[str, Any] = {
            "id": incident_id,
            "type": "incident_reference",
            "status": status,
        }

        response = await self.send_api_request(
            endpoint="incidents",
            method="PUT",
            json_data={"incidents": [incident]},
            headers={"From": from_email},
        )
        incidents = response.get("incidents", [])
        if not incidents:
            raise ValueError(
                f"PagerDuty returned an empty response while updating incident {incident_id}"
            )
        return incidents[0]

    async def create_incident_note(
        self,
        *,
        incident_id: str,
        from_email: str,
        content: str,
    ) -> dict[str, Any]:
        response = await self.send_api_request(
            endpoint=f"incidents/{incident_id}/notes",
            method="POST",
            json_data={"note": {"content": content}},
            headers={"From": from_email},
        )
        return response["note"]

    async def check_read_access(self, endpoint: str) -> None:
        """Raise when the token can't list *endpoint*. Asks for a single item and is
        never retried, so a rejected token or missing scope fails fast.
        Docs: https://docs.pagerduty.com/developer/api/reference/rest
        """
        response = await self.send_api_request(
            endpoint, query_params={"limit": 1}, skip_retry=True
        )
        # send_api_request turns a 404 into {}, but a list endpoint always answers
        # with its collection, so an empty body means the API URL is wrong.
        if not response:
            raise PagerDutyEndpointNotFoundError(endpoint)

    async def send_api_request(
        self,
        endpoint: str,
        method: str = "GET",
        query_params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
        extensions: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        skip_retry: bool = False,
    ) -> dict[str, Any]:
        logger.debug(
            f"Sending API request to {method} {endpoint} with query params: {query_params}"
        )
        if skip_retry:
            extensions = {**(extensions or {}), SKIP_RETRY_EXTENSION_KEY: True}

        self._rate_limiter.check_daily_budget(endpoint)

        async with self._rate_limiter:
            try:
                response = await self.http_client.request(
                    method=method,
                    url=f"{self.api_url}/{endpoint}",
                    params=query_params,
                    json=json_data,
                    extensions=extensions,
                    headers=headers,
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as e:
                status_code = e.response.status_code
                if status_code == HTTPStatus.NOT_FOUND:
                    logger.debug(
                        f"Resource not found at endpoint '{endpoint}' with params: {query_params}, method: {method}"
                    )
                    return {}

                if (
                    status_code == HTTPStatus.TOO_MANY_REQUESTS
                    and endpoint.startswith("analytics/")
                    and daily_quota_exhausted(e.response.headers)
                ):
                    raise PagerDutyDailyRateLimitExceededError(
                        f"PagerDuty analytics daily quota exhausted on {endpoint}."
                    ) from e

                logger.error(
                    f"HTTP error for endpoint '{endpoint}': Status code {status_code}, Method: {method}, Query params: {query_params}, Response text: {e.response.text}"
                )
                raise

            finally:
                if "response" in locals():
                    self._rate_limiter.update_rate_limits(response.headers, endpoint)

    async def fetch_and_cache_users(self) -> None:
        async for users in self.paginate_request_to_pager_duty(resource=USER_KEY):
            for user in users:
                event.attributes[user["id"]] = user["email"]
                event.attributes[f"{user['id']}:profile"] = {
                    "summary": user.get("name"),
                    "html_url": user.get("html_url"),
                }

    def get_cached_user(self, user_id: str) -> dict[str, Any] | None:
        return event.attributes.get(user_id)

    def get_cached_user_profile(self, user_id: str) -> dict[str, Any] | None:
        return event.attributes.get(f"{user_id}:profile")

    async def transform_user_ids_to_emails(
        self, schedules: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        await self.fetch_and_cache_users()

        for schedule in schedules:
            for user in schedule.get(USER_KEY, []):
                cached_user = self.get_cached_user(user["id"])
                if cached_user:
                    user["__email"] = cached_user
                else:
                    logger.debug(f"User ID {user['id']} not found in user cache")
                # Shift-based schedules only carry the user id.
                if "summary" not in user and (
                    profile := self.get_cached_user_profile(user["id"])
                ):
                    user.update(profile)
        return schedules

    async def enrich_incidents_with_analytics_data(
        self, incidents: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        if not incidents:
            return incidents
        logger.info(f"Enriching batch of {len(incidents)} incidents with analytics")
        service_ids = list({incident["service"]["id"] for incident in incidents})

        analytics_map = {}
        async for analytics_batch in self.get_incident_analytics_by_services(
            service_ids
        ):
            logger.info(f"Received analytics batch with {len(analytics_batch)} entries")
            analytics_map.update(
                {analytic["id"]: analytic for analytic in analytics_batch}
            )

        for incident in incidents:
            incident["__analytics"] = analytics_map.get(incident["id"])

        return incidents

    async def get_entity_custom_fields(
        self, entity_type: str, entity_id: str
    ) -> list[dict[str, Any]]:
        """Fetch custom field values for a single service or incident."""
        logger.debug(f"Fetching custom fields for {entity_type}/{entity_id}")
        data = await self.send_api_request(
            endpoint=f"{entity_type}/{entity_id}/custom_fields/values",
            method="GET",
        )
        return data.get("custom_fields", [])

    async def enrich_entities_with_custom_fields(
        self, entities: list[dict[str, Any]], entity_type: str
    ) -> list[dict[str, Any]]:
        """Enrich a batch of entities with their custom field values."""
        logger.info(f"Enriching {len(entities)} {entity_type} with custom fields")

        results = await asyncio.gather(
            *[
                self.get_entity_custom_fields(entity_type, entity["id"])
                for entity in entities
            ],
            return_exceptions=True,
        )
        for entity, result in zip(entities, results):
            if isinstance(result, Exception):
                logger.warning(
                    f"Failed to fetch custom fields for {entity_type}/{entity['id']}: {result}"
                )
                result = []
            entity["__custom_fields"] = result

        return entities

    def get_rate_limit_status(self) -> RateLimitInfo | None:
        """Return the most-recently observed per-minute rate-limit info, or None if unknown."""
        return self._rate_limiter.rate_limit_info
