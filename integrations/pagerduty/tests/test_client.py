import pytest
from typing import Any
from unittest.mock import AsyncMock, patch, MagicMock
import httpx
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError
from clients.pagerduty import PagerDutyClient
from clients.rate_limit_wrapper import MINUTE_POOL, PagerDutyRateLimitWrapper
from clients.rate_limiter import PagerDutyDailyRateLimitExceededError

TEST_INTEGRATION_CONFIG: dict[str, str] = {
    "token": "mock-token",
    "api_url": "https://api.pagerduty.com",
    "app_host": "https://app.example.com",
}

TEST_DATA: dict[str, list[dict[str, Any]]] = {
    "users": [
        {"id": "PU123", "email": "user1@example.com"},
        {"id": "PU456", "email": "user2@example.com"},
    ],
    "services": [
        {"id": "PS123", "name": "Service 1", "escalation_policy": {"id": "PE123"}},
        {"id": "PS456", "name": "Service 2", "escalation_policy": {"id": "PE456"}},
    ],
    "oncalls": [
        {
            "escalation_policy": {"id": "PE123"},
            "user": {"id": "PU123", "name": "User 1"},
        },
        {
            "escalation_policy": {"id": "PE456"},
            "user": {"id": "PU456", "name": "User 2"},
        },
    ],
    "schedules": [{"users": [{"id": "PU123"}, {"id": "PU456"}]}],
}


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    """Fixture to mock the Ocean context initialization."""
    try:
        mock_ocean_app = MagicMock()
        mock_ocean_app.config.integration.config = {
            "token": TEST_INTEGRATION_CONFIG["token"],
            "api_url": TEST_INTEGRATION_CONFIG["api_url"],
        }
        mock_ocean_app.config.client_timeout = 30.0
        mock_ocean_app.integration_router = MagicMock()
        mock_ocean_app.port_client = MagicMock()
        mock_ocean_app.base_url = TEST_INTEGRATION_CONFIG["app_host"]
        mock_ocean_app.cache_provider = AsyncMock()
        mock_ocean_app.cache_provider.get.return_value = None
        mock_ocean_app.centralized_rate_limiter = None

        def get_mock_external_access_token() -> str:
            return "pd_test_external_access_token"

        mock_ocean_app.load_external_oauth_access_token = get_mock_external_access_token
        initialize_port_ocean_context(mock_ocean_app)
    except PortOceanContextAlreadyInitializedError:
        pass


@pytest.fixture
def client() -> PagerDutyClient:
    """Create a PagerDuty client fixture."""
    return PagerDutyClient(**TEST_INTEGRATION_CONFIG)


class TestPagerDutyClient:
    def test_minute_pool_is_the_retry_limiter(self, client: PagerDutyClient) -> None:
        assert isinstance(client._rate_limiter, PagerDutyRateLimitWrapper)
        assert client._rate_limiter.pool == MINUTE_POOL
        assert client.http_client._retry_config is not None
        assert client.http_client._retry_config.rate_limiter is client._rate_limiter

    @pytest.mark.asyncio
    async def test_paginate_request_to_pager_duty(
        self, client: PagerDutyClient
    ) -> None:
        # Simulate multiple pages of data
        mock_responses = [
            MagicMock(
                json=lambda: {
                    "users": TEST_DATA["users"][:1],
                    "more": True,
                    "limit": 1,
                    "offset": 0,
                }
            ),
            MagicMock(json=lambda: {"users": TEST_DATA["users"][1:], "more": False}),
        ]

        with patch.object(client.http_client, "request", side_effect=mock_responses):
            collected_data: list[dict[str, Any]] = []
            async for page in client.paginate_request_to_pager_duty("users"):
                collected_data.extend(page)

            assert collected_data == TEST_DATA["users"]

    @pytest.mark.asyncio
    async def test_paginate_request_to_pager_duty_max_limit(
        self, client: PagerDutyClient
    ) -> None:
        from clients.pagerduty import MAX_PAGERDUTY_RESOURCES, PAGE_SIZE

        num_pages = MAX_PAGERDUTY_RESOURCES // PAGE_SIZE
        mock_responses: list[Any] = []

        for _ in range(num_pages):
            mock_responses.append(
                MagicMock(
                    json=lambda: {
                        "users": [{"id": "some_id"}],
                        "more": True,
                        "limit": PAGE_SIZE,
                    }
                )
            )

        with patch.object(client.http_client, "request", side_effect=mock_responses):
            collected_data: list[dict[str, Any]] = []
            async for page in client.paginate_request_to_pager_duty("users"):
                collected_data.extend(page)

            assert len(collected_data) == num_pages

    @pytest.mark.asyncio
    async def test_get_single_resource(self, client: PagerDutyClient) -> None:
        mock_response = MagicMock()
        mock_response.json.return_value = {"user": TEST_DATA["users"][0]}

        with patch.object(client.http_client, "request", return_value=mock_response):
            result = await client.get_single_resource("users", "PU123")
            assert result == {"user": TEST_DATA["users"][0]}

    @pytest.mark.asyncio
    async def test_create_webhooks_if_not_exists(self, client: PagerDutyClient) -> None:
        # Scenario 1: No existing webhooks
        no_webhook_response = MagicMock()
        no_webhook_response.json.return_value = {
            "webhook_subscriptions": [],
            "more": False,
        }

        create_webhook_response = MagicMock()
        create_webhook_response.json.return_value = {
            "webhook_subscription": {"id": "new-webhook"}
        }

        with patch.object(
            client.http_client,
            "request",
            side_effect=[no_webhook_response, create_webhook_response],
        ):
            await client.create_webhooks_if_not_exists()

        # Scenario 2: Webhook already exists
        existing_webhook_response = MagicMock()
        existing_webhook_response.json.return_value = {
            "webhook_subscriptions": [
                {
                    "delivery_method": {
                        "type": "http_delivery_method",
                        "url": f"{TEST_INTEGRATION_CONFIG['app_host']}/integration/webhook",
                    }
                }
            ],
            "more": False,
        }

        with patch.object(
            client.http_client,
            "request",
            return_value=existing_webhook_response,
        ):
            await client.create_webhooks_if_not_exists()

        # Scenario 3: No app host
        client_no_host = PagerDutyClient(
            token=TEST_INTEGRATION_CONFIG["token"],
            api_url=TEST_INTEGRATION_CONFIG["api_url"],
            app_host=None,
        )
        await client_no_host.create_webhooks_if_not_exists()

    @pytest.mark.asyncio
    async def test_get_oncall_user(self, client: PagerDutyClient) -> None:
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "oncalls": TEST_DATA["oncalls"],
            "more": False,
        }

        with patch.object(client.http_client, "request", return_value=mock_response):
            result = await client.get_oncall_user("PE123", "PE456")
            assert result == TEST_DATA["oncalls"]

    @pytest.mark.asyncio
    async def test_update_oncall_users(self, client: PagerDutyClient) -> None:
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "oncalls": TEST_DATA["oncalls"],
            "more": False,
        }

        with patch.object(client.http_client, "request", return_value=mock_response):
            services: list[dict[str, Any]] = TEST_DATA["services"].copy()
            updated = await client.update_oncall_users(services)

            assert len(updated) == len(services)
            for service in updated:
                assert "__oncall_user" in service
                matching_oncalls = [
                    oncall
                    for oncall in TEST_DATA["oncalls"]
                    if oncall["escalation_policy"]["id"]
                    == service["escalation_policy"]["id"]
                ]
                assert service["__oncall_user"] == matching_oncalls

    @pytest.mark.asyncio
    async def test_get_incident_analytics(self, client: PagerDutyClient) -> None:
        mock_response = MagicMock()
        expected_analytics: dict[str, int] = {
            "total_incidents": 10,
            "mean_time_to_resolve": 3600,
        }
        mock_response.json.return_value = expected_analytics

        with patch.object(client.http_client, "request", return_value=mock_response):
            result = await client.get_incident_analytics("INCIDENT123")
            assert result == expected_analytics

    @pytest.mark.asyncio
    async def test_get_service_analytics(self, client: PagerDutyClient) -> None:
        # Scenario 1: Successful data retrieval
        mock_response = MagicMock()
        analytics_response = [
            {"service_id": "SERVICE123", "mean_incidents": 2, "total_incidents": 5},
            {"service_id": "SERVICE456", "mean_incidents": 3, "total_incidents": 7},
        ]
        mock_response.json.return_value = {"data": analytics_response}

        with patch.object(client.http_client, "request", return_value=mock_response):
            result = await client.get_service_analytics(["SERVICE123", "SERVICE456"])
            assert result == analytics_response

    @pytest.mark.asyncio
    async def test_send_api_request(self, client: PagerDutyClient) -> None:
        # Successful request
        mock_response = MagicMock()
        mock_response.json.return_value = {"result": "success"}
        mock_response.raise_for_status.return_value = None

        with patch.object(client.http_client, "request", return_value=mock_response):
            result = await client.send_api_request("test/endpoint")
            assert result == {"result": "success"}

        # 404 request
        not_found_response = MagicMock()
        not_found_response.status_code = 404
        not_found_response.json.return_value = {}
        not_found_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "Not Found", request=MagicMock(), response=not_found_response
        )

        with patch.object(
            client.http_client,
            "request",
            return_value=not_found_response,
        ):
            result = await client.send_api_request("nonexistent/endpoint")
            assert result == {}

    @pytest.mark.asyncio
    async def test_send_api_request_converts_daily_exhausted_429(
        self, client: PagerDutyClient
    ) -> None:
        """A 429 carrying daily-quota-exhausted headers must surface as
        PagerDutyDailyRateLimitExceededError so callers can distinguish it from
        transient 429s and other errors."""
        rate_limit_429 = MagicMock()
        rate_limit_429.status_code = 429
        rate_limit_429.headers = httpx.Headers(
            {
                "ratelimit-remaining": "959",
                "daily-ratelimit-remaining": "-273",
                "daily-ratelimit-reset": "49015",
            }
        )
        rate_limit_429.raise_for_status.side_effect = httpx.HTTPStatusError(
            "Too Many Requests", request=MagicMock(), response=rate_limit_429
        )

        with patch.object(
            client.http_client, "request", AsyncMock(return_value=rate_limit_429)
        ):
            with pytest.raises(PagerDutyDailyRateLimitExceededError):
                await client.send_api_request(
                    "analytics/metrics/incidents/services", method="POST"
                )

    @pytest.mark.asyncio
    async def test_send_api_request_short_circuits_when_daily_budget_known_exhausted(
        self, client: PagerDutyClient
    ) -> None:
        """Once the rate limiter knows daily quota is gone, analytics calls must
        not even reach the HTTP layer."""
        from clients.rate_limiter import RateLimitInfo

        client._rate_limiter.daily_rate_limit_info = (
            RateLimitInfo.with_seconds_until_reset(
                limit=10, remaining=-1, seconds_until_reset=49015
            )
        )

        request_mock = AsyncMock()
        with patch.object(client.http_client, "request", request_mock):
            with pytest.raises(PagerDutyDailyRateLimitExceededError):
                await client.send_api_request(
                    "analytics/metrics/incidents/services", method="POST"
                )

        assert request_mock.await_count == 0

    @pytest.mark.asyncio
    async def test_send_api_request_daily_quota_does_not_block_rest_endpoints(
        self, client: PagerDutyClient
    ) -> None:
        """Daily-quota state from a prior analytics 429 must not block REST calls."""
        from clients.rate_limiter import RateLimitInfo

        client._rate_limiter.daily_rate_limit_info = (
            RateLimitInfo.with_seconds_until_reset(
                limit=10, remaining=-1, seconds_until_reset=49015
            )
        )

        rest_response = MagicMock()
        rest_response.json.return_value = {"result": "ok"}
        rest_response.raise_for_status.return_value = None
        rest_response.headers = httpx.Headers(
            {
                "ratelimit-limit": "960",
                "ratelimit-remaining": "900",
                "ratelimit-reset": "30",
            }
        )

        with patch.object(client.http_client, "request", return_value=rest_response):
            result = await client.send_api_request("services")
            assert result == {"result": "ok"}

    @pytest.mark.asyncio
    async def test_transform_user_ids_to_emails(self, client: PagerDutyClient) -> None:
        # Mock the fetch_and_cache_users method to populate user cache
        async def mock_fetch_and_cache_users() -> None:
            pass

        # Mock get_cached_user to return emails
        def mock_get_cached_user(user_id: str) -> str | None:
            user_map = {"PU123": "user1@example.com", "PU456": "user2@example.com"}
            return user_map.get(user_id)

        with patch.object(
            client, "fetch_and_cache_users", side_effect=mock_fetch_and_cache_users
        ):
            with (
                patch.object(
                    client, "get_cached_user", side_effect=mock_get_cached_user
                ),
                patch.object(client, "get_cached_user_profile", return_value=None),
            ):
                schedules: list[dict[str, Any]] = TEST_DATA["schedules"].copy()
                transformed = await client.transform_user_ids_to_emails(schedules)

                assert len(transformed[0]["users"]) == 2
                assert transformed[0]["users"][0]["__email"] == "user1@example.com"
                assert transformed[0]["users"][1]["__email"] == "user2@example.com"

    @pytest.mark.asyncio
    async def test_users_without_a_summary_get_their_name_and_url(
        self, client: PagerDutyClient
    ) -> None:
        profile = {"summary": "Ada", "html_url": "https://x.pagerduty.com/users/U1"}
        schedules: list[dict[str, Any]] = [
            {
                "users": [
                    {"id": "U1", "type": "user_reference"},
                    {"id": "U2", "type": "user_reference", "summary": "Kept"},
                ]
            }
        ]

        with (
            patch.object(client, "fetch_and_cache_users", AsyncMock()),
            patch.object(client, "get_cached_user", return_value="a@example.com"),
            patch.object(client, "get_cached_user_profile", return_value=profile),
        ):
            result = await client.transform_user_ids_to_emails(schedules)

        assert result[0]["users"][0]["summary"] == "Ada"
        assert result[0]["users"][0]["html_url"] == profile["html_url"]
        assert result[0]["users"][1]["summary"] == "Kept"

    def test_from_ocean_configuration(self) -> None:
        client = PagerDutyClient.from_ocean_configuration()

        assert client.token == TEST_INTEGRATION_CONFIG["token"]
        assert client.api_url == TEST_INTEGRATION_CONFIG["api_url"]
        assert client.app_host == TEST_INTEGRATION_CONFIG["app_host"]

    def test_get_auth_header(self, client: PagerDutyClient) -> None:
        # Test OAuth token
        oauth_token = "pd_test_token"
        assert client._get_auth_header(oauth_token) == "Bearer pd_test_token"

        # Test regular token
        regular_token = "test_token"
        assert client._get_auth_header(regular_token) == "Token token=test_token"

    def test_refresh_request_auth_creds(self, client: PagerDutyClient) -> None:
        # Create a mock request with headers
        request = httpx.Request("GET", "https://api.pagerduty.com/test")
        request.headers = httpx.Headers()
        refreshed_request = client.refresh_request_auth_creds(request)
        assert (
            refreshed_request.headers["Authorization"]
            == "Bearer pd_test_external_access_token"
        )

    def test_headers_property(self) -> None:
        # Test with OAuth token
        oauth_client = PagerDutyClient(
            token="pd_test_token",
            api_url=TEST_INTEGRATION_CONFIG["api_url"],
            app_host=TEST_INTEGRATION_CONFIG["app_host"],
        )
        oauth_headers = oauth_client.headers
        assert oauth_headers["Content-Type"] == "application/json"
        assert oauth_headers["Authorization"] == "Bearer pd_test_token"
        assert oauth_headers["Accept"] == "application/vnd.pagerduty+json;version=2"

        # Test with regular token
        regular_client = PagerDutyClient(
            token="test_token",
            api_url=TEST_INTEGRATION_CONFIG["api_url"],
            app_host=TEST_INTEGRATION_CONFIG["app_host"],
        )
        regular_headers = regular_client.headers
        assert regular_headers["Content-Type"] == "application/json"
        assert regular_headers["Authorization"] == "Token token=test_token"
        assert "Accept" not in regular_headers

    @pytest.mark.asyncio
    async def test_refresh_request_auth_creds_fallback_to_token(
        self, client: PagerDutyClient
    ) -> None:
        # Setup
        request = httpx.Request("GET", "https://api.pagerduty.com")
        request.headers = httpx.Headers()

        # Execute
        with patch(
            "port_ocean.context.ocean.ocean.app.load_external_oauth_access_token",
            return_value=None,
        ):
            result = client.refresh_request_auth_creds(request)

        # Assert
        assert result.headers["Authorization"] == "Token token=mock-token"

    @pytest.mark.asyncio
    async def test_update_incident_acknowledge(self, client: PagerDutyClient) -> None:
        incident_response = {
            "incidents": [
                {
                    "id": "PIJ90N7",
                    "status": "acknowledged",
                    "html_url": "https://example.pagerduty.com/incidents/PIJ90N7",
                }
            ]
        }
        mock_response = MagicMock()
        mock_response.json.return_value = incident_response
        mock_response.raise_for_status.return_value = None

        with patch.object(
            client.http_client, "request", return_value=mock_response
        ) as mock_request:
            result = await client.update_incident(
                incident_id="PIJ90N7",
                status="acknowledged",
                from_email="oncall@example.com",
            )

        assert result == incident_response["incidents"][0]
        mock_request.assert_awaited_once()
        assert mock_request.await_args is not None
        call_kwargs = mock_request.await_args.kwargs
        assert call_kwargs["method"] == "PUT"
        assert call_kwargs["url"] == "https://api.pagerduty.com/incidents"
        assert call_kwargs["json"] == {
            "incidents": [
                {
                    "id": "PIJ90N7",
                    "type": "incident_reference",
                    "status": "acknowledged",
                }
            ]
        }
        assert call_kwargs["headers"] == {"From": "oncall@example.com"}

    @pytest.mark.asyncio
    async def test_update_incident_resolve(self, client: PagerDutyClient) -> None:
        incident_response = {
            "incidents": [
                {
                    "id": "PIJ90N7",
                    "status": "resolved",
                    "html_url": "https://example.pagerduty.com/incidents/PIJ90N7",
                }
            ]
        }
        mock_response = MagicMock()
        mock_response.json.return_value = incident_response
        mock_response.raise_for_status.return_value = None

        with patch.object(
            client.http_client, "request", return_value=mock_response
        ) as mock_request:
            result = await client.update_incident(
                incident_id="PIJ90N7",
                status="resolved",
                from_email="oncall@example.com",
            )

        assert result == incident_response["incidents"][0]
        assert mock_request.await_args is not None
        call_kwargs = mock_request.await_args.kwargs
        assert call_kwargs["json"] == {
            "incidents": [
                {
                    "id": "PIJ90N7",
                    "type": "incident_reference",
                    "status": "resolved",
                }
            ]
        }

    @pytest.mark.asyncio
    async def test_create_incident_note(self, client: PagerDutyClient) -> None:
        note_response = {
            "note": {
                "id": "PWL7QXS",
                "content": "Restarted the service",
            }
        }
        mock_response = MagicMock()
        mock_response.json.return_value = note_response
        mock_response.raise_for_status.return_value = None

        with patch.object(
            client.http_client, "request", return_value=mock_response
        ) as mock_request:
            result = await client.create_incident_note(
                incident_id="PIJ90N7",
                from_email="oncall@example.com",
                content="Restarted the service",
            )

        assert result == note_response["note"]
        assert mock_request.await_args is not None
        call_kwargs = mock_request.await_args.kwargs
        assert call_kwargs["method"] == "POST"
        assert call_kwargs["url"] == "https://api.pagerduty.com/incidents/PIJ90N7/notes"
        assert call_kwargs["json"] == {"note": {"content": "Restarted the service"}}

    @pytest.mark.asyncio
    async def test_get_entity_custom_fields(self, client: PagerDutyClient) -> None:
        """Test fetching custom fields for a single entity."""
        custom_fields_response = {
            "custom_fields": [
                {
                    "id": "FIELD1",
                    "name": "team",
                    "display_name": "Team",
                    "data_type": "string",
                    "field_type": "single_value",
                    "type": "field_value",
                    "value": {"value": "Platform"},
                }
            ]
        }
        mock_response = MagicMock()
        mock_response.json.return_value = custom_fields_response
        mock_response.raise_for_status.return_value = None

        with patch.object(client.http_client, "request", return_value=mock_response):
            result = await client.get_entity_custom_fields("services", "PS123")
            assert len(result) == 1
            assert result[0]["name"] == "team"
            assert result[0]["value"]["value"] == "Platform"

    @pytest.mark.asyncio
    async def test_get_entity_custom_fields_empty(
        self, client: PagerDutyClient
    ) -> None:
        """Test that custom fields returns empty list when no fields exist."""
        mock_response = MagicMock()
        mock_response.json.return_value = {"custom_fields": []}
        mock_response.raise_for_status.return_value = None

        with patch.object(client.http_client, "request", return_value=mock_response):
            result = await client.get_entity_custom_fields("services", "PS123")
            assert result == []

    @pytest.mark.asyncio
    async def test_enrich_entities_with_custom_fields(
        self, client: PagerDutyClient
    ) -> None:
        """Test batch enrichment of entities with custom fields."""
        entities = [
            {"id": "PS123", "name": "Service 1"},
            {"id": "PS456", "name": "Service 2"},
        ]

        custom_fields_1 = [{"id": "F1", "name": "team", "value": {"value": "Alpha"}}]
        custom_fields_2 = [{"id": "F1", "name": "team", "value": {"value": "Beta"}}]

        with patch.object(
            client,
            "get_entity_custom_fields",
            side_effect=[custom_fields_1, custom_fields_2],
        ):
            result = await client.enrich_entities_with_custom_fields(
                entities, "services"
            )

        assert len(result) == 2
        assert result[0]["__custom_fields"] == custom_fields_1
        assert result[1]["__custom_fields"] == custom_fields_2

    @pytest.mark.asyncio
    async def test_enrich_entities_with_custom_fields_partial_empty(
        self, client: PagerDutyClient
    ) -> None:
        """Test that entities with no custom fields get an empty list."""
        entities = [
            {"id": "PS123", "name": "Service 1"},
            {"id": "PS456", "name": "Service 2"},
        ]

        custom_fields_1 = [{"id": "F1", "name": "team", "value": {"value": "Alpha"}}]

        with patch.object(
            client,
            "get_entity_custom_fields",
            side_effect=[custom_fields_1, []],
        ):
            result = await client.enrich_entities_with_custom_fields(
                entities, "services"
            )

        assert result[0]["__custom_fields"] == custom_fields_1
        assert result[1]["__custom_fields"] == []


@pytest.mark.asyncio
async def test_check_read_access_asks_for_one_item_without_retry() -> None:
    from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY

    client = PagerDutyClient("mock-token", "https://api.pagerduty.com", None)
    response = MagicMock(status_code=200)
    response.json.return_value = {"services": []}
    response.headers = {}
    client.http_client.request = AsyncMock(return_value=response)  # type: ignore[method-assign]

    await client.check_read_access("services")

    kwargs = client.http_client.request.call_args.kwargs
    assert kwargs["url"] == "https://api.pagerduty.com/services"
    assert kwargs["params"] == {"limit": 1}
    assert kwargs["extensions"] == {SKIP_RETRY_EXTENSION_KEY: True}


@pytest.mark.asyncio
async def test_check_read_access_raises_when_the_endpoint_is_not_found() -> None:
    from clients.pagerduty import PagerDutyEndpointNotFoundError

    client = PagerDutyClient("mock-token", "https://api.pagerduty.com", None)
    response = MagicMock(status_code=404)
    response.headers = {}
    client.http_client.request = AsyncMock(  # type: ignore[method-assign]
        side_effect=httpx.HTTPStatusError("404", request=MagicMock(), response=response)
    )

    with pytest.raises(PagerDutyEndpointNotFoundError):
        await client.check_read_access("services")
