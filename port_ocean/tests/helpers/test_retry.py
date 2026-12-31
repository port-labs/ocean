import pytest
from typing import Any
from collections.abc import AsyncIterator, Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from http import HTTPStatus
import httpx

from port_ocean.helpers.retry import (
    RetryConfig,
    RetryTransport,
    SKIP_RETRY_EXTENSION_KEY,
    register_retry_config_callback,
    register_on_retry_callback,
)
import port_ocean.helpers.retry as retry_module
import port_ocean.helpers.sync_tier as sync_tier_module
from port_ocean.context.event import EventType


class TestRetryConfig:
    def test_default_configuration(self) -> None:
        """Test RetryConfig with default parameters."""
        config = RetryConfig()

        assert config.max_attempts == 10
        assert config.max_backoff_wait == 60.0
        assert config.base_delay == 0.1
        assert config.jitter_ratio == 0.1
        assert config.respect_retry_after_header is True
        assert config.retryable_methods == frozenset(
            ["HEAD", "GET", "PUT", "DELETE", "OPTIONS", "TRACE"]
        )
        assert config.retry_status_codes == frozenset(
            [
                HTTPStatus.TOO_MANY_REQUESTS,
                HTTPStatus.REQUEST_TIMEOUT,
                HTTPStatus.BAD_GATEWAY,
                HTTPStatus.SERVICE_UNAVAILABLE,
                HTTPStatus.GATEWAY_TIMEOUT,
                HTTPStatus.UNAUTHORIZED,
            ]
        )
        assert config.retry_after_headers == ["Retry-After", "x-ratelimit-reset"]
        assert config.ignore_retry_after_status_codes == frozenset()
        assert config.rate_limiter is None

    @pytest.mark.asyncio
    async def test_rate_limiter_on_send_attempt(self) -> None:
        limiter = AsyncMock()
        limiter.acquire = AsyncMock(return_value=True)
        limiter.record_rate_limit_response = AsyncMock()
        config = RetryConfig(rate_limiter=limiter)
        transport = RetryTransport(wrapped_transport=Mock())
        transport._retry_config = config
        request = httpx.Request("GET", "https://example.com")
        response = httpx.Response(200, request=request)

        async def send(_request: httpx.Request) -> httpx.Response:
            return response

        result = await transport._retry_operation_async(request, send)
        assert result is response
        limiter.acquire.assert_awaited_once()
        limiter.record_rate_limit_response.assert_awaited_once_with(response)

    def test_custom_configuration(self) -> None:
        """Test RetryConfig with custom parameters."""
        config = RetryConfig(
            max_attempts=5,
            max_backoff_wait=30.0,
            base_delay=2.0,
            jitter_ratio=0.2,
            respect_retry_after_header=False,
            retryable_methods=["GET", "POST"],
            retry_after_headers=["X-Custom-Retry", "Retry-After"],
            additional_retry_status_codes=[418, 420],
            ignore_retry_after_status_codes=[HTTPStatus.INTERNAL_SERVER_ERROR],
        )

        assert config.max_attempts == 5
        assert config.max_backoff_wait == 30.0
        assert config.base_delay == 2.0
        assert config.jitter_ratio == 0.2
        assert config.respect_retry_after_header is False
        assert config.retryable_methods == frozenset(["GET", "POST"])
        # Should include defaults + additional codes
        expected_codes = frozenset(
            [
                HTTPStatus.TOO_MANY_REQUESTS,
                HTTPStatus.REQUEST_TIMEOUT,
                HTTPStatus.BAD_GATEWAY,
                HTTPStatus.SERVICE_UNAVAILABLE,
                HTTPStatus.GATEWAY_TIMEOUT,
                HTTPStatus.UNAUTHORIZED,
                418,
                420,
            ]
        )
        assert config.retry_status_codes == expected_codes
        assert config.retry_after_headers == [
            "X-Custom-Retry",
            "Retry-After",
            "x-ratelimit-reset",
        ]
        assert config.ignore_retry_after_status_codes == frozenset(
            [HTTPStatus.INTERNAL_SERVER_ERROR]
        )

    def test_additional_status_codes(self) -> None:
        """Test that additional status codes extend defaults."""
        config = RetryConfig(
            additional_retry_status_codes=[418, 420],
        )

        # Should include defaults + additional codes
        expected_codes = frozenset(
            [
                HTTPStatus.TOO_MANY_REQUESTS,
                HTTPStatus.REQUEST_TIMEOUT,
                HTTPStatus.BAD_GATEWAY,
                HTTPStatus.SERVICE_UNAVAILABLE,
                HTTPStatus.GATEWAY_TIMEOUT,
                HTTPStatus.UNAUTHORIZED,
                418,
                420,
            ]
        )
        assert config.retry_status_codes == expected_codes

    def test_invalid_jitter_ratio(self) -> None:
        """Test that invalid jitter ratio raises ValueError."""
        with pytest.raises(
            ValueError, match="Jitter ratio should be between 0 and 0.5"
        ):
            RetryConfig(jitter_ratio=0.6)

        with pytest.raises(
            ValueError, match="Jitter ratio should be between 0 and 0.5"
        ):
            RetryConfig(jitter_ratio=-0.1)

    def test_empty_additional_status_codes(self) -> None:
        """Test that empty additional status codes work correctly."""
        config = RetryConfig(additional_retry_status_codes=[])
        assert config.retry_status_codes == frozenset(
            [
                HTTPStatus.TOO_MANY_REQUESTS,
                HTTPStatus.REQUEST_TIMEOUT,
                HTTPStatus.BAD_GATEWAY,
                HTTPStatus.SERVICE_UNAVAILABLE,
                HTTPStatus.GATEWAY_TIMEOUT,
                HTTPStatus.UNAUTHORIZED,
            ]
        )


class TestRetryConfigCallback:
    def setup_method(self) -> None:
        """Reset global callback state before each test."""
        retry_module._RETRY_CONFIG_CALLBACK = None
        retry_module._ON_RETRY_CALLBACK = None

    def test_register_retry_config_callback(self) -> None:
        """Test registering a retry config callback."""

        def mock_callback() -> RetryConfig:
            return RetryConfig(max_attempts=5)

        register_retry_config_callback(mock_callback)

        assert retry_module._RETRY_CONFIG_CALLBACK is mock_callback
        config = retry_module._RETRY_CONFIG_CALLBACK()
        assert config.max_attempts == 5

    def test_register_on_retry_callback(self) -> None:
        """Test registering an on retry callback."""

        def mock_callback(request: httpx.Request) -> httpx.Request:
            return request

        register_on_retry_callback(mock_callback)

        assert retry_module._ON_RETRY_CALLBACK is mock_callback

    def test_callback_overwrite(self) -> None:
        """Test that registering a new callback overwrites the previous one."""

        def callback1() -> RetryConfig:
            return RetryConfig(max_attempts=1)

        def callback2() -> RetryConfig:
            return RetryConfig(max_attempts=2)

        register_retry_config_callback(callback1)
        assert retry_module._RETRY_CONFIG_CALLBACK is not None
        assert retry_module._RETRY_CONFIG_CALLBACK().max_attempts == 1

        register_retry_config_callback(callback2)
        assert retry_module._RETRY_CONFIG_CALLBACK is not None
        assert retry_module._RETRY_CONFIG_CALLBACK().max_attempts == 2


class TestRetryTransport:
    def setup_method(self) -> None:
        """Reset global callback state before each test."""
        retry_module._RETRY_CONFIG_CALLBACK = None
        retry_module._ON_RETRY_CALLBACK = None

    def test_retry_transport_with_direct_config(self) -> None:
        """Test RetryTransport with direct retry_config parameter."""
        mock_transport = Mock()
        config = RetryConfig(max_attempts=5)

        transport = RetryTransport(
            wrapped_transport=mock_transport,
            retry_config=config,
        )

        assert transport._retry_config is config
        assert transport._retry_config.max_attempts == 5

    def test_retry_transport_with_callback(self) -> None:
        """Test RetryTransport using registered callback."""

        def mock_callback() -> RetryConfig:
            return RetryConfig(max_attempts=7)

        register_retry_config_callback(mock_callback)

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        assert transport._retry_config.max_attempts == 7

    def test_retry_transport_priority_order(self) -> None:
        """Test that direct config takes priority over callback."""

        def mock_callback() -> RetryConfig:
            return RetryConfig(max_attempts=7)

        register_retry_config_callback(mock_callback)

        mock_transport = Mock()
        direct_config = RetryConfig(max_attempts=5)

        transport = RetryTransport(
            wrapped_transport=mock_transport,
            retry_config=direct_config,
        )

        assert transport._retry_config.max_attempts == 5  # Direct config wins

    def test_retry_transport_default_config(self) -> None:
        """Test RetryTransport with no config or callback."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        assert transport._retry_config.max_attempts == 10  # Default value
        assert transport._retry_config.retry_after_headers == [
            "Retry-After",
            "x-ratelimit-reset",
        ]

    def test_is_retryable_method(self) -> None:
        """Test _is_retryable_method functionality."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        # Test with default retryable methods
        mock_request = Mock()
        mock_request.method = "GET"
        mock_request.extensions = {}

        assert transport._is_retryable_method(mock_request) is True

        mock_request.method = "POST"
        assert transport._is_retryable_method(mock_request) is False

        # Test with retryable extension
        mock_request.extensions = {"retryable": True}
        assert transport._is_retryable_method(mock_request) is True

    def test_is_retryable_method_with_skip_retry_true(self) -> None:
        """Test that skip_retry=True opts out of retries for retryable methods."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_request.extensions = {SKIP_RETRY_EXTENSION_KEY: True}

        assert transport._is_retryable_method(mock_request) is False

    def test_is_retryable_method_with_skip_retry_false(self) -> None:
        """Test that skip_retry=False does not opt out of retries."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_request.extensions = {SKIP_RETRY_EXTENSION_KEY: False}

        assert transport._is_retryable_method(mock_request) is True

    def test_should_retry(self) -> None:
        """Test _should_retry functionality."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.status_code = 429
        assert transport._should_retry(mock_response) is True

        mock_response.status_code = 200
        assert transport._should_retry(mock_response) is False

    def test_parse_retry_header(self) -> None:
        """Test _parse_retry_header functionality."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        # Test numeric seconds
        assert transport._parse_retry_header("30") == 30.0

        # Test numeric epoch timestamp (future): should be treated as reset time
        with patch("port_ocean.helpers.retry.datetime") as mock_datetime:
            mock_datetime.now.return_value.timestamp.return_value = 1_700_000_000
            assert (
                transport._parse_retry_header(str(1_700_000_005)) == 5.0
            )  # 5 seconds in the future

            # Past timestamps should not result in negative sleep
            assert transport._parse_retry_header(str(1_699_999_000)) == 0.0

        # Test invalid numeric
        assert transport._parse_retry_header("invalid") is None

        # Test ISO date (would need proper date parsing test)
        # This is a basic test - actual date parsing would need more complex setup
        assert (
            transport._parse_retry_header("2023-12-01T12:00:00Z") is None
        )  # Will fail parsing

    def test_retry_operation_uses_previous_response_headers_for_sleep(self) -> None:
        """Ensure previous response headers are passed into _calculate_sleep on retries."""
        mock_transport = Mock()
        transport = RetryTransport(
            wrapped_transport=mock_transport, retry_config=RetryConfig(max_attempts=2)
        )

        # First response triggers retry and includes Retry-After header
        response1 = Mock()
        response1.status_code = HTTPStatus.TOO_MANY_REQUESTS
        response1.headers = {"Retry-After": "5"}
        response1.close = Mock()

        # Second response succeeds
        response2 = Mock()
        response2.status_code = HTTPStatus.OK
        response2.headers = {}

        send_method = Mock(side_effect=[response1, response2])
        request = Mock()

        with patch.object(
            transport, "_calculate_sleep", return_value=0.0
        ) as calc_sleep:
            with patch("port_ocean.helpers.retry.time.sleep") as sleep:
                transport._retry_operation(request, send_method)

        # Called exactly once: before second attempt
        assert calc_sleep.call_count == 1
        _, headers_arg, status_code_arg = calc_sleep.call_args.args
        assert headers_arg == response1.headers
        assert status_code_arg == response1.status_code
        sleep.assert_called_once_with(0.0)

    @pytest.mark.asyncio
    async def test_retry_operation_async_uses_previous_response_headers_for_sleep(
        self,
    ) -> None:
        """Async variant: ensure previous response headers are passed into _calculate_sleep on retries."""
        mock_transport = Mock()
        transport = RetryTransport(
            wrapped_transport=mock_transport, retry_config=RetryConfig(max_attempts=2)
        )

        response1 = Mock()
        response1.status_code = HTTPStatus.TOO_MANY_REQUESTS
        response1.headers = {"Retry-After": "5"}
        response1.aclose = AsyncMock()

        response2 = Mock()
        response2.status_code = HTTPStatus.OK
        response2.headers = {}

        # Provide stable in-order responses across awaits
        responses = iter([response1, response2])

        async def send_method_iter(req: httpx.Request) -> httpx.Response:
            return next(responses)

        request = httpx.Request("GET", "https://example.com")

        with patch.object(
            transport, "_calculate_sleep", return_value=0.0
        ) as calc_sleep:
            with patch(
                "port_ocean.helpers.retry.asyncio.sleep",
                new=AsyncMock(return_value=None),
            ):
                await transport._retry_operation_async(request, send_method_iter)

        assert calc_sleep.call_count == 1
        _, headers_arg, status_code_arg = calc_sleep.call_args.args
        assert headers_arg == response1.headers
        assert status_code_arg == response1.status_code

    @pytest.mark.asyncio
    async def test_retries_when_body_read_fails_for_chunked_response(self) -> None:
        """
        If the response has no Content-Length (likely chunked) and reading the body raises
        an httpx HTTPError (e.g. RemoteProtocolError / incomplete chunked read), the error
        should occur inside the retry loop and be retried.
        """
        mock_transport = Mock()
        transport = RetryTransport(
            wrapped_transport=mock_transport,
            retry_config=RetryConfig(max_attempts=2),
        )

        class FailingAsyncStream(httpx.AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                yield b'{"partial":'
                raise httpx.RemoteProtocolError(
                    "peer closed connection without sending complete message body (incomplete chunked read)"
                )

            async def aclose(self) -> None:
                return None

        request = httpx.Request("GET", "https://example.com")

        # First attempt returns a chunked/unknown-length response whose body read fails.
        response1 = httpx.Response(200, headers={}, stream=FailingAsyncStream())

        # Second attempt succeeds with a known-length body to avoid extra reads in logging.
        ok_body = b'{"ok": true}'
        response2 = httpx.Response(
            200, headers={"Content-Length": str(len(ok_body))}, content=ok_body
        )

        mock_transport.handle_async_request = AsyncMock(
            side_effect=[response1, response2]
        )
        fake_ocean = SimpleNamespace(
            config=SimpleNamespace(streaming=SimpleNamespace(enabled=False))
        )

        with (
            patch.object(transport, "_calculate_sleep", return_value=0.0),
            patch(
                "port_ocean.helpers.retry.asyncio.sleep",
                new=AsyncMock(return_value=None),
            ),
            patch.object(retry_module, "ocean", fake_ocean),
        ):
            result = await transport.handle_async_request(request)

        assert mock_transport.handle_async_request.await_count == 2
        assert result.status_code == 200
        assert result.content == ok_body

    def test_calculate_sleep_ignores_retry_after_for_configured_status_codes(
        self,
    ) -> None:
        """When configured, status codes should ignore Retry-After and use exponential backoff."""
        mock_transport = Mock()
        config = RetryConfig(
            base_delay=1.0,
            jitter_ratio=0.0,
            respect_retry_after_header=True,
            retry_after_headers=["Retry-After"],
            ignore_retry_after_status_codes=[HTTPStatus.INTERNAL_SERVER_ERROR],
            apply_sync_tier_jitter=False,  # not under test here; avoid depending on ocean.config
        )
        transport = RetryTransport(
            wrapped_transport=mock_transport, retry_config=config
        )

        # 500 with Retry-After header should still use exponential backoff (attempt 1 => 1.0s)
        assert (
            transport._calculate_sleep(
                1,
                {"Retry-After": "30"},
                status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            )
            == 1.0
        )

        # Non-ignored status codes should still respect Retry-After when enabled
        assert (
            transport._calculate_sleep(
                1,
                {"Retry-After": "30"},
                status_code=HTTPStatus.TOO_MANY_REQUESTS,
            )
            == 30.0
        )

    @pytest.mark.asyncio
    async def test_before_retry_refreshes_request(self) -> None:
        """before_retry_async can return a refreshed request used for retry."""

        class TestRetryTransport(RetryTransport):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self.sent_requests: list[httpx.Request] = []
                self._refreshed_request: httpx.Request | None = None

            async def before_retry_async(
                self,
                request: httpx.Request,
                response: httpx.Response | None,
                sleep_time: float,
                attempt: int,
            ) -> httpx.Request | None:
                return self._refreshed_request

        mock_transport = Mock()
        original_request = httpx.Request("GET", "https://example.com")
        refreshed_request = httpx.Request(
            "GET", "https://example.com", headers={"Authorization": "Bearer new-token"}
        )

        transport = TestRetryTransport(
            wrapped_transport=mock_transport, retry_config=RetryConfig(max_attempts=2)
        )
        transport._refreshed_request = refreshed_request

        response1 = Mock()
        response1.status_code = HTTPStatus.TOO_MANY_REQUESTS
        response1.headers = {"Retry-After": "1"}
        response1.aclose = AsyncMock()

        response2 = Mock()
        response2.status_code = HTTPStatus.OK
        response2.headers = {}

        async def send_method(req: httpx.Request) -> httpx.Response:
            transport.sent_requests.append(req)
            return response1 if len(transport.sent_requests) == 1 else response2

        with patch(
            "port_ocean.helpers.retry.asyncio.sleep",
            new=AsyncMock(return_value=None),
        ):
            result = await transport._retry_operation_async(
                original_request, send_method
            )

        assert result.status_code == HTTPStatus.OK
        assert len(transport.sent_requests) == 2
        assert transport.sent_requests[0] is original_request
        assert transport.sent_requests[1] is refreshed_request

    @pytest.mark.asyncio
    async def test_before_retry_after_sleep_async_refreshes_request(self) -> None:
        """before_retry_after_sleep_async can refresh a request after the retry sleep."""

        class TestRetryTransport(RetryTransport):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self.events: list[str] = []

            async def before_retry_async(
                self,
                request: httpx.Request,
                response: httpx.Response | None,
                sleep_time: float,
                attempt: int,
            ) -> httpx.Request | None:
                self.events.append("before_retry_async")
                return httpx.Request(
                    request.method, request.url, headers={"X-Hook": "before-sleep"}
                )

            async def before_retry_after_sleep_async(
                self,
                request: httpx.Request,
                response: httpx.Response | None,
                sleep_time: float,
                attempt: int,
            ) -> httpx.Request | None:
                self.events.append("before_retry_after_sleep_async")
                assert request.headers["X-Hook"] == "before-sleep"
                return httpx.Request(
                    request.method, request.url, headers={"X-Hook": "after-sleep"}
                )

        mock_transport = Mock()
        original_request = httpx.Request("GET", "https://example.com")
        sent_hook_headers: list[str | None] = []
        transport = TestRetryTransport(
            wrapped_transport=mock_transport,
            retry_config=RetryConfig(max_attempts=2, base_delay=0, jitter_ratio=0),
        )

        response1 = Mock()
        response1.status_code = HTTPStatus.TOO_MANY_REQUESTS
        response1.headers = {}
        response1.aclose = AsyncMock()

        response2 = Mock()
        response2.status_code = HTTPStatus.OK
        response2.headers = {}

        async def send_method(req: httpx.Request) -> httpx.Response:
            sent_hook_headers.append(req.headers.get("X-Hook"))
            return response1 if len(sent_hook_headers) == 1 else response2

        async def sleep(_: float) -> None:
            transport.events.append("sleep")

        with patch(
            "port_ocean.helpers.retry.asyncio.sleep",
            new=AsyncMock(side_effect=sleep),
        ):
            result = await transport._retry_operation_async(
                original_request, send_method
            )

        assert result.status_code == HTTPStatus.OK
        assert transport.events == [
            "before_retry_async",
            "sleep",
            "before_retry_after_sleep_async",
        ]
        assert sent_hook_headers == [None, "after-sleep"]

    @pytest.mark.asyncio
    async def test_after_retry_called_on_response(self) -> None:
        """after_retry_async is called when a response is received."""

        class TestRetryTransport(RetryTransport):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self.after_retry_calls: list[
                    tuple[httpx.Request, httpx.Response, int]
                ] = []

            async def after_retry_async(
                self,
                request: httpx.Request,
                response: httpx.Response,
                attempt: int,
            ) -> None:
                self.after_retry_calls.append((request, response, attempt))

        mock_transport = Mock()
        transport = TestRetryTransport(
            wrapped_transport=mock_transport, retry_config=RetryConfig(max_attempts=2)
        )

        response1 = Mock()
        response1.status_code = HTTPStatus.TOO_MANY_REQUESTS
        response1.headers = {"Retry-After": "1"}
        response1.aclose = AsyncMock()

        response2 = Mock()
        response2.status_code = HTTPStatus.OK
        response2.headers = {}

        async def send_method(req: httpx.Request) -> httpx.Response:
            return response1 if len(transport.after_retry_calls) == 0 else response2

        request = httpx.Request("GET", "https://example.com")

        with patch(
            "port_ocean.helpers.retry.asyncio.sleep",
            new=AsyncMock(return_value=None),
        ):
            await transport._retry_operation_async(request, send_method)

        assert len(transport.after_retry_calls) == 2
        assert transport.after_retry_calls[0][1] is response1
        assert transport.after_retry_calls[0][2] == 1
        assert transport.after_retry_calls[1][1] is response2
        assert transport.after_retry_calls[1][2] == 2


class TestRetryConfigIntegration:
    """Integration tests for retry configuration."""

    def setup_method(self) -> None:
        """Reset global callback state before each test."""
        retry_module._RETRY_CONFIG_CALLBACK = None
        retry_module._ON_RETRY_CALLBACK = None

    def test_integration_style_config(self) -> None:
        """Test configuration similar to GitHub integration."""

        def integration_retry_config() -> RetryConfig:
            return RetryConfig(
                max_attempts=10,
                max_backoff_wait=60.0,
                base_delay=1.0,
                jitter_ratio=0.1,
                respect_retry_after_header=True,
                retry_after_headers=["X-RateLimit-Reset", "Retry-After"],
                additional_retry_status_codes=[HTTPStatus.FORBIDDEN],
            )

        register_retry_config_callback(integration_retry_config)

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        assert transport._retry_config.max_attempts == 10
        assert transport._retry_config.base_delay == 1.0
        assert transport._retry_config.retry_after_headers == [
            "X-RateLimit-Reset",
            "Retry-After",
            "x-ratelimit-reset",
        ]
        assert HTTPStatus.FORBIDDEN in transport._retry_config.retry_status_codes


class TestAuthRefreshPostRetry:
    """POST requests retry only on 401 when an auth refresh callback is registered."""

    def setup_method(self) -> None:
        retry_module._RETRY_CONFIG_CALLBACK = None
        retry_module._ON_RETRY_CALLBACK = None

    def teardown_method(self) -> None:
        retry_module._ON_RETRY_CALLBACK = None

    @staticmethod
    def _register_refresh_callback() -> Mock:
        def refresh(request: httpx.Request) -> httpx.Request:
            request.headers["Authorization"] = "Bearer refreshed"
            return request

        callback = Mock(side_effect=refresh)
        register_on_retry_callback(callback)
        return callback

    @staticmethod
    def _transport(responses: list[Any]) -> tuple[RetryTransport, list[httpx.Request]]:
        sent: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            outcome = responses.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return httpx.Response(outcome, request=request)

        transport = RetryTransport(
            wrapped_transport=httpx.MockTransport(handler),
            retry_config=RetryConfig(
                max_attempts=3, base_delay=0, apply_sync_tier_jitter=False
            ),
        )
        return transport, sent

    @pytest.mark.asyncio
    async def test_post_retries_on_401_with_refreshed_auth(self) -> None:
        callback = self._register_refresh_callback()
        transport, sent = self._transport([401, 200])

        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.post("https://api.example.com/items", json={})

        assert response.status_code == 200
        assert len(sent) == 2
        assert sent[1].headers["Authorization"] == "Bearer refreshed"
        callback.assert_called_once()

    def test_sync_post_retries_on_401(self) -> None:
        self._register_refresh_callback()
        transport, sent = self._transport([401, 200])

        with httpx.Client(transport=transport) as client:
            response = client.post("https://api.example.com/items", json={})

        assert response.status_code == 200
        assert len(sent) == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "status_code",
        [
            HTTPStatus.TOO_MANY_REQUESTS,
            HTTPStatus.BAD_GATEWAY,
            HTTPStatus.SERVICE_UNAVAILABLE,
        ],
    )
    async def test_post_does_not_retry_on_other_retryable_statuses(
        self, status_code: int
    ) -> None:
        self._register_refresh_callback()
        transport, sent = self._transport([status_code, 200])

        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.post("https://api.example.com/items", json={})

        assert response.status_code == status_code
        assert len(sent) == 1

    @pytest.mark.asyncio
    async def test_post_does_not_retry_on_timeout(self) -> None:
        self._register_refresh_callback()
        transport, sent = self._transport([httpx.ReadTimeout("timeout"), 200])

        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(httpx.ReadTimeout):
                await client.post("https://api.example.com/items", json={})

        assert len(sent) == 1

    @pytest.mark.asyncio
    async def test_post_not_retried_without_refresh_callback(self) -> None:
        transport, sent = self._transport([401, 200])

        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.post("https://api.example.com/items", json={})

        assert response.status_code == 401
        assert len(sent) == 1

    @pytest.mark.asyncio
    async def test_post_in_retryable_methods_keeps_full_retry_behavior(self) -> None:
        self._register_refresh_callback()
        sent: list[httpx.Request] = []
        responses = [HTTPStatus.BAD_GATEWAY, 200]

        def handler(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return httpx.Response(responses.pop(0), request=request)

        transport = RetryTransport(
            wrapped_transport=httpx.MockTransport(handler),
            retry_config=RetryConfig(
                max_attempts=3,
                base_delay=0,
                apply_sync_tier_jitter=False,
                retryable_methods=["GET", "POST"],
            ),
        )

        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.post("https://api.example.com/items", json={})

        assert response.status_code == 200
        assert len(sent) == 2

    @pytest.mark.asyncio
    async def test_skip_retry_extension_disables_post_auth_retry(self) -> None:
        self._register_refresh_callback()
        transport, sent = self._transport([401, 200])

        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.post(
                "https://api.example.com/items",
                json={},
                extensions={SKIP_RETRY_EXTENSION_KEY: True},
            )

        assert response.status_code == 401
        assert len(sent) == 1


class TestResponseSizeLogging:
    """Tests for response size logging functionality."""

    def setup_method(self) -> None:
        """Reset global callback state before each test."""
        retry_module._RETRY_CONFIG_CALLBACK = None
        retry_module._ON_RETRY_CALLBACK = None

    def test_should_log_response_size_with_logger(self) -> None:
        """Test _should_log_response_size returns True when logger is present and not getport.io."""
        mock_transport = Mock()
        mock_logger = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.url.host = "api.example.com"

        assert transport._should_log_response_size(mock_request) is True

    def test_should_log_response_size_without_logger(self) -> None:
        """Test _should_log_response_size returns False when no logger."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_request = Mock()
        mock_request.url.host = "api.example.com"

        assert transport._should_log_response_size(mock_request) is False

    def test_should_log_response_size_getport_io(self) -> None:
        """Test _should_log_response_size returns False for getport.io domains."""
        mock_transport = Mock()
        mock_logger = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.url.host = "api.getport.io"

        assert transport._should_log_response_size(mock_request) is False

    def test_get_content_length_from_headers(self) -> None:
        """Test _get_content_length extracts content length from headers."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {"Content-Length": "1024"}

        assert transport._get_content_length(mock_response) == 1024

    def test_get_content_length_case_insensitive(self) -> None:
        """Test _get_content_length works with case insensitive headers."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {"content-length": "2048"}

        assert transport._get_content_length(mock_response) == 2048

    @patch("port_ocean.helpers.sync_tier.ocean")
    def test_get_content_length_no_header(self, mock_ocean: Mock) -> None:
        """Test _get_content_length returns 0 when no content-length header and streaming enabled."""
        mock_ocean.config.streaming.enabled = True
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {}
        mock_response.num_bytes_downloaded = 0

        assert transport._get_content_length(mock_response) == 0

    def test_get_content_length_invalid_value(self) -> None:
        """Test _get_content_length handles invalid header values."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {"Content-Length": "invalid"}

        # Should raise ValueError when converting to int
        with pytest.raises(ValueError):
            transport._get_content_length(mock_response)

    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_with_content_length(self, mock_cast: Mock) -> None:
        """Test _log_response_size logs when Content-Length header is present."""
        mock_transport = Mock()
        mock_logger = Mock()
        mock_cast.return_value = mock_logger
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_url = Mock()
        mock_url.host = "api.example.com"
        mock_url.configure_mock(__str__=lambda self: "https://api.example.com/data")
        mock_request.url = mock_url

        mock_response = Mock()
        mock_response.headers = {"Content-Length": "1024"}

        transport._log_response_size(mock_request, mock_response)

        mock_logger.info.assert_called_once_with(
            "Response for GET https://api.example.com/data - Size: 1024 bytes"
        )

    @patch("port_ocean.helpers.sync_tier.ocean")
    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_without_content_length(
        self, mock_cast: Mock, mock_ocean: Mock
    ) -> None:
        """Test _log_response_size does nothing when no Content-Length header."""
        mock_ocean.config.streaming.enabled = True
        mock_transport = Mock()
        mock_logger = Mock()
        mock_cast.return_value = mock_logger
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "POST"
        mock_url = Mock()
        mock_url.host = "api.example.com"
        mock_url.configure_mock(__str__=lambda self: "https://api.example.com/create")
        mock_request.url = mock_url

        mock_response = Mock()
        mock_response.headers = {}
        mock_response.num_bytes_downloaded = 0

        transport._log_response_size(mock_request, mock_response)

        mock_response.read.assert_not_called()
        mock_logger.info.assert_not_called()

    # Read error path removed since _log_response_size no longer reads body

    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_skips_when_should_not_log(self, mock_cast: Mock) -> None:
        """Test _log_response_size skips logging when _should_log_response_size returns False."""
        mock_transport = Mock()
        mock_logger = Mock()
        mock_cast.return_value = mock_logger
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.url.host = "api.getport.io"  # This should skip logging

        mock_response = Mock()
        mock_response.headers = {"Content-Length": "1024"}

        transport._log_response_size(mock_request, mock_response)

        mock_logger.info.assert_not_called()


class TestResponseSizeLoggingIntegration:
    """Integration tests to verify response consumption works after size logging."""

    def setup_method(self) -> None:
        """Reset global callback state before each test."""
        retry_module._RETRY_CONFIG_CALLBACK = None
        retry_module._ON_RETRY_CALLBACK = None

    @patch("port_ocean.helpers.sync_tier.ocean")
    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_preserves_json_consumption(
        self, mock_cast: Mock, mock_ocean: Mock
    ) -> None:
        """When no Content-Length, no logging/reading occurs; response usable."""
        mock_ocean.config.streaming.enabled = True
        mock_transport = Mock()
        mock_logger = Mock()
        mock_cast.return_value = mock_logger
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_request.url.host = "api.example.com"

        mock_response = Mock()
        mock_response.headers = {}
        mock_response.num_bytes_downloaded = 0
        mock_response.json.return_value = {"message": "test", "data": [1, 2, 3]}

        transport._log_response_size(mock_request, mock_response)

        mock_logger.info.assert_not_called()
        result = mock_response.json()
        assert result == {"message": "test", "data": [1, 2, 3]}
        mock_response.read.assert_not_called()

    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_with_content_length_preserves_json(
        self, mock_cast: Mock
    ) -> None:
        """Test that _log_response_size with Content-Length header preserves JSON consumption."""
        mock_transport = Mock()
        mock_logger = Mock()
        mock_cast.return_value = mock_logger
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "POST"
        mock_request.url.host = "api.example.com"

        # Create a mock response with Content-Length header
        mock_response = Mock()
        mock_response.headers = {"Content-Length": "1024"}
        mock_response.json.return_value = {"status": "success", "id": 123}

        # Call the logging function
        transport._log_response_size(mock_request, mock_response)

        # Verify logging occurred
        mock_logger.info.assert_called_once()

        # Verify that response.json() can still be called
        result = mock_response.json()
        assert result == {"status": "success", "id": 123}

        # Verify that read was NOT called since we had Content-Length
        mock_response.read.assert_not_called()

    @patch("port_ocean.helpers.sync_tier.ocean")
    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_preserves_text_consumption(
        self, mock_cast: Mock, mock_ocean: Mock
    ) -> None:
        """When no Content-Length, no logging/reading; response.text still accessible."""
        mock_ocean.config.streaming.enabled = True
        mock_transport = Mock()
        mock_logger = Mock()
        mock_cast.return_value = mock_logger
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_request.url.host = "api.example.com"

        mock_response = Mock()
        mock_response.headers = {}
        mock_response.num_bytes_downloaded = 0
        mock_response.text = "Hello, World! This is a test response."

        transport._log_response_size(mock_request, mock_response)

        mock_logger.info.assert_not_called()
        assert mock_response.text == "Hello, World! This is a test response."
        mock_response.read.assert_not_called()


class TestGetContentLength:
    """Tests for the _get_content_length method."""

    def test_get_content_length_from_header(self) -> None:
        """Test getting content length from Content-Length header."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {"Content-Length": "2048"}

        result = transport._get_content_length(mock_response)
        assert result == 2048

    def test_get_content_length_lowercase_header(self) -> None:
        """Test getting content length from lowercase content-length header."""
        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {"content-length": "4096"}

        result = transport._get_content_length(mock_response)
        assert result == 4096

    @patch("port_ocean.helpers.retry.ocean")  # streaming flag is read here
    def test_get_content_length_from_read_when_no_header(
        self, mock_ocean: Mock
    ) -> None:
        """Test getting content length by reading response when no header and streaming disabled."""
        mock_ocean.config.streaming.enabled = False

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {}
        mock_response.read.return_value = b"test response body"

        result = transport._get_content_length(mock_response)
        assert result == 18  # len("test response body")
        mock_response.read.assert_called_once()

    @patch("port_ocean.helpers.sync_tier.ocean")
    def test_get_content_length_from_num_bytes_downloaded(
        self, mock_ocean: Mock
    ) -> None:
        """Test getting content length from num_bytes_downloaded when streaming enabled."""
        mock_ocean.config.streaming.enabled = True

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {}
        mock_response.num_bytes_downloaded = 8192

        result = transport._get_content_length(mock_response)
        assert result == 8192

    @patch("port_ocean.helpers.sync_tier.ocean")
    def test_get_content_length_returns_zero_when_nothing_available(
        self, mock_ocean: Mock
    ) -> None:
        """Test getting content length returns 0 when no data available."""
        mock_ocean.config.streaming.enabled = True

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport)

        mock_response = Mock()
        mock_response.headers = {}
        mock_response.num_bytes_downloaded = 0

        result = transport._get_content_length(mock_response)
        assert result == 0


class TestMonitorIntegrationInRetry:
    """Tests for monitor integration in RetryTransport."""

    def setup_method(self) -> None:
        """Reset global callback state before each test."""
        retry_module._RETRY_CONFIG_CALLBACK = None
        retry_module._ON_RETRY_CALLBACK = None

    @patch("port_ocean.helpers.retry.get_monitor")
    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_records_to_monitor(
        self, mock_cast: Mock, mock_get_monitor: Mock
    ) -> None:
        """Test that _log_response_size records size to monitor when tracking is active."""
        mock_logger = Mock()
        mock_cast.return_value = mock_logger

        mock_monitor = Mock()
        mock_monitor.current_tracking_kind = "test-kind-0"
        mock_get_monitor.return_value = mock_monitor

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_url = Mock()
        mock_url.host = "api.example.com"
        mock_url.configure_mock(__str__=lambda self: "https://api.example.com/data")
        mock_request.url = mock_url

        mock_response = Mock()
        mock_response.headers = {"Content-Length": "1024"}

        transport._log_response_size(mock_request, mock_response)

        mock_get_monitor.assert_called_once()
        mock_monitor.record_response_size.assert_called_once_with(1024)

    @patch("port_ocean.helpers.retry.get_monitor")
    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_logs_debug_when_no_tracking(
        self, mock_cast: Mock, mock_get_monitor: Mock
    ) -> None:
        """Test that _log_response_size logs debug when no tracking is active."""
        mock_logger = Mock()
        mock_cast.return_value = mock_logger

        mock_monitor = Mock()
        mock_monitor.current_tracking_kind = None
        mock_get_monitor.return_value = mock_monitor

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_url = Mock()
        mock_url.host = "api.example.com"
        mock_url.configure_mock(__str__=lambda self: "https://api.example.com/data")
        mock_request.url = mock_url

        mock_response = Mock()
        mock_response.headers = {"Content-Length": "1024"}

        transport._log_response_size(mock_request, mock_response)

        mock_monitor.record_response_size.assert_not_called()
        # Should log debug message about no active tracking
        mock_logger.debug.assert_called()

    @patch("port_ocean.helpers.retry.get_monitor")
    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_handles_monitor_exception(
        self, mock_cast: Mock, mock_get_monitor: Mock
    ) -> None:
        """Test that _log_response_size handles monitor exceptions gracefully."""
        mock_logger = Mock()
        mock_cast.return_value = mock_logger

        mock_get_monitor.side_effect = Exception("Monitor error")

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_url = Mock()
        mock_url.host = "api.example.com"
        mock_url.configure_mock(__str__=lambda self: "https://api.example.com/data")
        mock_request.url = mock_url

        mock_response = Mock()
        mock_response.headers = {"Content-Length": "1024"}

        # Should not raise exception
        transport._log_response_size(mock_request, mock_response)

        # Should log debug about error
        mock_logger.debug.assert_called()

    @patch("port_ocean.helpers.retry.get_monitor")
    @patch("port_ocean.helpers.retry.cast")
    def test_log_response_size_skips_zero_content_length(
        self, mock_cast: Mock, mock_get_monitor: Mock
    ) -> None:
        """Test that _log_response_size skips recording when content length is 0."""
        mock_logger = Mock()
        mock_cast.return_value = mock_logger

        mock_monitor = Mock()
        mock_monitor.current_tracking_kind = "test-kind-0"
        mock_get_monitor.return_value = mock_monitor

        mock_transport = Mock()
        transport = RetryTransport(wrapped_transport=mock_transport, logger=mock_logger)

        mock_request = Mock()
        mock_request.method = "GET"
        mock_url = Mock()
        mock_url.host = "api.example.com"
        mock_request.url = mock_url

        mock_response = Mock()
        mock_response.headers = {}  # No Content-Length
        mock_response.num_bytes_downloaded = 0

        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.streaming.enabled = True
            transport._log_response_size(mock_request, mock_response)

        # Should not call monitor when content length is 0
        mock_get_monitor.assert_not_called()


class TestSyncTierJitter:
    """Background sync work (full/partial resync, incremental) should back off harder
    than user-facing work (actions, live-events/webhooks) when both share rate-limit
    pressure on the same token.

    RetryConfig.sync_tier_multiplier is a plain float, fixed once at construction --
    auto-derived from settings under the assumption that one pod runs one mode (a separate
    pod per incremental sync, full/partial resync, actions, and live-events).
    """

    def _listener(
        self,
        should_resync: bool = False,
        should_process_webhooks: bool = False,
        should_run_actions: bool = False,
    ) -> SimpleNamespace:
        return SimpleNamespace(
            should_resync=should_resync,
            should_process_webhooks=should_process_webhooks,
            should_run_actions=should_run_actions,
        )

    def _transport(self, **config_kwargs: Any) -> RetryTransport:
        config_kwargs.setdefault("base_delay", 1.0)
        config_kwargs.setdefault("jitter_ratio", 0.0)
        config_kwargs.setdefault("max_backoff_wait", 60.0)
        config = RetryConfig(**config_kwargs)
        return RetryTransport(wrapped_transport=Mock(), retry_config=config)

    def test_sync_tier_multiplier_defaults_to_1_when_undetectable(self) -> None:
        """When settings aren't available (e.g. ocean.config not accessible), auto-
        detection can't determine a mode, so the multiplier is 1.0 and jitter is a
        no-op -- same as pre-feature behavior. Explicitly simulated rather than relying
        on ocean.config being untouched, since it's global, mutable, process-wide state
        that other tests running earlier in the same process may have already set."""
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            del mock_ocean.config  # any access now raises AttributeError
            transport = self._transport()
            assert transport._retry_config.sync_tier_multiplier == 1.0
            assert transport._calculate_sleep(1, {}) == 1.0

    def test_apply_sync_tier_jitter_false_forces_multiplier_to_1(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(should_resync=True)
            mock_ocean.config.integration.incremental_sync_enabled = False
            transport = self._transport(apply_sync_tier_jitter=False)
            assert transport._retry_config.sync_tier_multiplier == 1.0
            assert transport._calculate_sleep(1, {}) == 1.0

    def test_resync_pod_scales_exponential_backoff(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(should_resync=True)
            mock_ocean.config.integration.incremental_sync_enabled = False
            transport = self._transport()
            assert transport._calculate_sleep(1, {}) == pytest.approx(1.25)

    def test_incremental_pod_scales_exponential_backoff(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(should_resync=True)
            mock_ocean.config.integration.incremental_sync_enabled = True
            transport = self._transport()
            assert transport._calculate_sleep(1, {}) == pytest.approx(1.10)

    def test_webhooks_pod_does_not_stretch_backoff(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(
                should_process_webhooks=True
            )
            mock_ocean.config.integration.incremental_sync_enabled = False
            transport = self._transport()
            assert transport._calculate_sleep(1, {}) == pytest.approx(1.00)

    def test_actions_pod_does_not_stretch_backoff(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(should_run_actions=True)
            mock_ocean.config.integration.incremental_sync_enabled = False
            transport = self._transport()
            assert transport._calculate_sleep(1, {}) == pytest.approx(1.00)

    def test_tier_jitter_also_scales_retry_after_header_path(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(should_resync=True)
            mock_ocean.config.integration.incremental_sync_enabled = False
            transport = self._transport()
            assert transport._calculate_sleep(
                1, {"Retry-After": "10"}
            ) == pytest.approx(12.5)

    def test_scaled_sleep_is_still_clamped_to_max_backoff_wait(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(should_resync=True)
            mock_ocean.config.integration.incremental_sync_enabled = False
            transport = self._transport(base_delay=50.0, max_backoff_wait=55.0)
            # 50.0 * 1.25 == 62.5, should be clamped to max_backoff_wait
            assert transport._calculate_sleep(1, {}) == 55.0

    def test_high_priority_tiers_use_smallest_multiplier(self) -> None:
        assert sync_tier_module.DEFAULT_SYNC_TIER_MULTIPLIERS[
            EventType.HTTP_REQUEST
        ] == pytest.approx(1.00)
        assert sync_tier_module.DEFAULT_SYNC_TIER_MULTIPLIERS[
            EventType.ACTION_RUN
        ] == pytest.approx(1.00)

    def test_retry_config_stores_derived_multiplier(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(should_resync=True)
            mock_ocean.config.integration.incremental_sync_enabled = False
            config = RetryConfig(max_backoff_wait=2070.0)
            assert config.sync_tier_multiplier == pytest.approx(1.25)
            assert config.max_backoff_wait == 2070.0

    def test_retry_config_action_run_uses_high_tier_multiplier(self) -> None:
        with patch("port_ocean.helpers.sync_tier.ocean") as mock_ocean:
            mock_ocean.config.event_listener = self._listener(should_run_actions=True)
            mock_ocean.config.integration.incremental_sync_enabled = False
            config = RetryConfig(max_backoff_wait=2070.0)
            assert config.sync_tier_multiplier == pytest.approx(1.00)


class _RecordingStream(httpx.AsyncByteStream, httpx.SyncByteStream):
    def __init__(self) -> None:
        self.was_read = False

    def __iter__(self) -> Iterator[bytes]:
        self.was_read = True
        yield b"data: {}\n\n"

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self:
            yield chunk


@pytest.mark.parametrize(
    "content_type, read_ahead",
    [
        ("text/event-stream", False),
        ("Text/Event-Stream; charset=utf-8", False),
        ("application/json", True),
    ],
)
class TestEventStreamIsNotReadAhead:
    """The caller must get an event stream while it is still open."""

    @staticmethod
    def _transport(content_type: str, body: _RecordingStream) -> RetryTransport:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, headers={"content-type": content_type}, stream=body
            )

        # A logger turns on response size logging, which also reads the body.
        return RetryTransport(
            wrapped_transport=httpx.MockTransport(respond), logger=Mock()
        )

    @pytest.mark.asyncio
    async def test_async(self, content_type: str, read_ahead: bool) -> None:
        body = _RecordingStream()
        transport = self._transport(content_type, body)

        with patch.object(retry_module, "ocean") as mock_ocean:
            mock_ocean.config.streaming.enabled = False
            await transport.handle_async_request(
                httpx.Request("GET", "https://example.com/stream")
            )

        assert body.was_read is read_ahead

    def test_sync(self, content_type: str, read_ahead: bool) -> None:
        body = _RecordingStream()
        transport = self._transport(content_type, body)

        with patch.object(retry_module, "ocean") as mock_ocean:
            mock_ocean.config.streaming.enabled = False
            transport.handle_request(httpx.Request("GET", "https://example.com/stream"))

        assert body.was_read is read_ahead
