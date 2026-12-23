"""Tests for main resync function"""

import asyncio
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any, cast
from collections.abc import AsyncGenerator, AsyncIterator, Callable
import httpx
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from port_ocean.exceptions.core import OceanAbortException

from http_server.overrides import HttpServerResourceConfig, HttpServerSelector


async def mock_resolve_single_endpoint() -> (
    AsyncGenerator[list[tuple[str, dict[str, str]]], None]
):
    """Helper mock generator that yields a single batch with one endpoint"""
    yield [("/api/v1/users", {})]


async def mock_process_endpoints(
    endpoints: list[tuple[str, dict[str, str]]],
    fetch_fn: Any,
    concurrency_limit: int = 10,
) -> AsyncGenerator[list[dict[str, Any]], None]:
    """Mock concurrent processing that just calls fetch_fn for each endpoint"""
    for endpoint, path_params in endpoints:
        async for batch in fetch_fn(endpoint, path_params):
            yield batch


class TestListResponseHandling:
    """Test cases for list response auto-detection"""

    @pytest.mark.asyncio
    async def test_auto_detect_list_response(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that direct list responses are auto-detected and data_path is set to '.'"""
        with patch(
            "port_ocean.context.ocean.ocean.integration.on_resync",
            lambda fn, kind=None: fn,
        ):
            import main

            mock_client = AsyncMock()

            mock_resource_config = MagicMock(spec=HttpServerResourceConfig)
            mock_selector = MagicMock(spec=HttpServerSelector)
            mock_selector.method = "GET"
            mock_selector.query_params = {}
            mock_selector.headers = {}
            # data_path not set - will default to '.'
            mock_resource_config.selector = mock_selector

            monkeypatch.setattr(
                main, "event", SimpleNamespace(resource_config=mock_resource_config)
            )

            with (
                patch(
                    "main.get_client", new_callable=AsyncMock, return_value=mock_client
                ),
                patch(
                    "main.resolve_dynamic_endpoints",
                    return_value=mock_resolve_single_endpoint(),
                ),
                patch(
                    "main.process_endpoints_concurrently",
                    side_effect=mock_process_endpoints,
                ),
                patch(
                    "http_server.helpers.utils.JQEntityProcessorSync"
                ) as mock_jq_sync,
            ):
                direct_list_response = [
                    {"id": 1, "name": "Alice"},
                    {"id": 2, "name": "Bob"},
                ]

                async def mock_fetch_paginated_data(*args: Any, **kwargs: Any) -> Any:
                    yield [direct_list_response]

                mock_client.fetch_paginated_data = mock_fetch_paginated_data

                mock_jq_sync._search.return_value = direct_list_response

                assert main.resync_resources is not None
                result = main.resync_resources("/api/v1/users")
                result_iter = cast(AsyncIterator[list[dict[str, Any]]], result)

                batch = await result_iter.__anext__()

                assert len(batch) == 2
                assert batch[0]["id"] == 1
                assert batch[1]["id"] == 2

                mock_jq_sync._search.assert_called()

    @pytest.mark.asyncio
    async def test_warning_logged_when_not_list_and_no_data_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that warning is logged when response is not a list and data_path is missing"""
        with patch(
            "port_ocean.context.ocean.ocean.integration.on_resync",
            lambda fn, kind=None: fn,
        ):
            import main

            mock_client = AsyncMock()

            mock_resource_config = MagicMock(spec=HttpServerResourceConfig)
            mock_selector = MagicMock(spec=HttpServerSelector)
            mock_selector.method = "GET"
            mock_selector.query_params = {}
            mock_selector.headers = {}
            # data_path not set - will default to '.'
            mock_resource_config.selector = mock_selector

            monkeypatch.setattr(
                main, "event", SimpleNamespace(resource_config=mock_resource_config)
            )

            with (
                patch(
                    "main.get_client", new_callable=AsyncMock, return_value=mock_client
                ),
                patch(
                    "main.resolve_dynamic_endpoints",
                    return_value=mock_resolve_single_endpoint(),
                ),
                patch(
                    "main.process_endpoints_concurrently",
                    side_effect=mock_process_endpoints,
                ),
                patch("main.logger") as mock_logger,
            ):
                object_response = {"data": [{"id": 1, "name": "Alice"}]}

                async def mock_fetch_paginated_data(*args: Any, **kwargs: Any) -> Any:
                    yield [object_response]

                mock_client.fetch_paginated_data = mock_fetch_paginated_data

                assert main.resync_resources is not None
                result = main.resync_resources("/api/v1/users")
                result_iter = cast(AsyncIterator[list[dict[str, Any]]], result)

                batch = await result_iter.__anext__()

                mock_logger.warning.assert_called()
                warning_call = mock_logger.warning.call_args[0][0]
                assert "not a list" in warning_call
                assert "data_path" in warning_call

                assert batch == [object_response]

    @pytest.mark.asyncio
    async def test_explicit_data_path_used_when_provided(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that explicit data_path is used when provided (no auto-detection)"""
        with patch(
            "port_ocean.context.ocean.ocean.integration.on_resync",
            lambda fn, kind=None: fn,
        ):
            import main

            mock_client = AsyncMock()

            mock_resource_config = MagicMock(spec=HttpServerResourceConfig)
            mock_selector = MagicMock(spec=HttpServerSelector)
            mock_selector.method = "GET"
            mock_selector.query_params = {}
            mock_selector.headers = {}
            mock_selector.data_path = ".data.users"
            mock_resource_config.selector = mock_selector

            monkeypatch.setattr(
                main, "event", SimpleNamespace(resource_config=mock_resource_config)
            )

            with (
                patch(
                    "main.get_client", new_callable=AsyncMock, return_value=mock_client
                ),
                patch(
                    "main.resolve_dynamic_endpoints",
                    return_value=mock_resolve_single_endpoint(),
                ),
                patch(
                    "main.process_endpoints_concurrently",
                    side_effect=mock_process_endpoints,
                ),
                patch(
                    "http_server.helpers.utils.JQEntityProcessorSync"
                ) as mock_jq_sync,
            ):
                object_response = {"data": {"users": [{"id": 1, "name": "Alice"}]}}

                async def mock_fetch_paginated_data(*args: Any, **kwargs: Any) -> Any:
                    yield [object_response]

                mock_client.fetch_paginated_data = mock_fetch_paginated_data

                extracted_users = [{"id": 1, "name": "Alice"}]
                mock_jq_sync._search.return_value = extracted_users

                assert main.resync_resources is not None
                result = main.resync_resources("/api/v1/users")
                result_iter = cast(AsyncIterator[list[dict[str, Any]]], result)

                batch = await result_iter.__anext__()

                mock_jq_sync._search.assert_called_with(object_response, ".data.users")

                assert len(batch) == 1
                assert batch[0]["id"] == 1


def _http_status_error(status_code: int, url: str) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", url)
    response = httpx.Response(status_code, request=request)
    return httpx.HTTPStatusError(
        f"Client error '{status_code}'", request=request, response=response
    )


FetchFn = Callable[..., AsyncGenerator[list[dict[str, Any]], None]]


class TestFetchErrorHandling:
    """Fetch errors must fail the kind so reconciliation does not delete entities"""

    async def _run_resync(
        self,
        monkeypatch: pytest.MonkeyPatch,
        kind: str,
        endpoints: list[tuple[str, dict[str, str]]],
        fetch_paginated_data: FetchFn,
        collected: list[list[dict[str, Any]]],
        endpoint_batches: list[list[tuple[str, dict[str, str]]]] | None = None,
        use_real_concurrency: bool = False,
    ) -> None:
        with patch(
            "port_ocean.context.ocean.ocean.integration.on_resync",
            lambda fn, kind=None: fn,
        ):
            import main

            mock_client = AsyncMock()
            mock_client.fetch_paginated_data = fetch_paginated_data

            mock_resource_config = MagicMock(spec=HttpServerResourceConfig)
            mock_selector = MagicMock(spec=HttpServerSelector)
            mock_selector.method = "GET"
            mock_selector.query_params = {}
            mock_selector.headers = {}
            mock_resource_config.selector = mock_selector

            monkeypatch.setattr(
                main, "event", SimpleNamespace(resource_config=mock_resource_config)
            )

            async def resolve(
                *args: Any, **kwargs: Any
            ) -> AsyncGenerator[list[tuple[str, dict[str, str]]], None]:
                for batch in endpoint_batches or [endpoints]:
                    yield batch

            with (
                patch(
                    "main.get_client", new_callable=AsyncMock, return_value=mock_client
                ),
                patch("main.resolve_dynamic_endpoints", side_effect=resolve),
                (
                    nullcontext()
                    if use_real_concurrency
                    else patch(
                        "main.process_endpoints_concurrently",
                        side_effect=mock_process_endpoints,
                    )
                ),
                patch("main.get_endpoint_cache", return_value=None),
            ):
                assert main.resync_resources is not None
                result = cast(
                    AsyncIterator[list[dict[str, Any]]], main.resync_resources(kind)
                )
                async for batch in result:
                    collected.append(batch)

    @pytest.mark.asyncio
    async def test_static_endpoint_http_error_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def fetch(
            endpoint: str, **kwargs: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            raise _http_status_error(403, f"https://example.com{endpoint}")
            yield []  # Make this a generator

        collected: list[list[dict[str, Any]]] = []
        with pytest.raises(httpx.HTTPStatusError):
            await self._run_resync(
                monkeypatch,
                "/api/v1/users",
                [("/api/v1/users", {})],
                fetch,
                collected,
            )
        assert collected == []

    @pytest.mark.asyncio
    async def test_static_endpoint_network_error_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def fetch(
            endpoint: str, **kwargs: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            raise httpx.ConnectError("Connection refused")
            yield []  # Make this a generator

        collected: list[list[dict[str, Any]]] = []
        with pytest.raises(httpx.ConnectError):
            await self._run_resync(
                monkeypatch,
                "/api/v1/users",
                [("/api/v1/users", {})],
                fetch,
                collected,
            )

    @pytest.mark.asyncio
    async def test_path_param_endpoint_failure_yields_others_then_aborts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def fetch(
            endpoint: str, **kwargs: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            if endpoint == "/api/teams/t2/members":
                raise _http_status_error(403, f"https://example.com{endpoint}")
            yield [{"id": endpoint}]

        collected: list[list[dict[str, Any]]] = []
        with pytest.raises(OceanAbortException, match="1 endpoint") as exc_info:
            await self._run_resync(
                monkeypatch,
                "/api/teams/{team_id}/members",
                [
                    ("/api/teams/t1/members", {"team_id": "t1"}),
                    ("/api/teams/t2/members", {"team_id": "t2"}),
                    ("/api/teams/t3/members", {"team_id": "t3"}),
                ],
                fetch,
                collected,
            )
        assert "/api/teams/t2/members: 403 Forbidden" in str(exc_info.value)

        assert collected == [
            [{"id": "/api/teams/t1/members"}],
            [{"id": "/api/teams/t3/members"}],
        ]

    @pytest.mark.asyncio
    async def test_abort_message_truncates_many_failed_endpoints(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        failing = [f"/api/teams/t{i}/members" for i in range(1, 8)]

        async def fetch(
            endpoint: str, **kwargs: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            if endpoint in failing:
                raise _http_status_error(403, f"https://example.com{endpoint}")
            yield [{"id": endpoint}]

        endpoints = [(ep, {"team_id": ep.split("/")[3]}) for ep in failing]
        collected: list[list[dict[str, Any]]] = []
        with pytest.raises(OceanAbortException) as exc_info:
            await self._run_resync(
                monkeypatch,
                "/api/teams/{team_id}/members",
                endpoints,
                fetch,
                collected,
            )

        message = str(exc_info.value)
        assert "7 endpoint(s)" in message
        assert "and 2 more" in message
        assert message.count("403") == 5

    @pytest.mark.asyncio
    async def test_path_param_endpoint_404_is_skipped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def fetch(
            endpoint: str, **kwargs: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            if endpoint == "/api/teams/t2/members":
                raise _http_status_error(404, f"https://example.com{endpoint}")
            yield [{"id": endpoint}]

        collected: list[list[dict[str, Any]]] = []
        await self._run_resync(
            monkeypatch,
            "/api/teams/{team_id}/members",
            [
                ("/api/teams/t1/members", {"team_id": "t1"}),
                ("/api/teams/t2/members", {"team_id": "t2"}),
            ],
            fetch,
            collected,
        )

        assert collected == [[{"id": "/api/teams/t1/members"}]]

    @pytest.mark.asyncio
    async def test_concurrent_fan_out_failure_does_not_cancel_other_endpoints(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Uses the real concurrent merge: an endpoint that fails while others
        are still in flight must not cancel them, and later resolved batches
        must still be fetched before the kind is failed."""
        completed: list[str] = []

        async def fetch(
            endpoint: str, **kwargs: Any
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            if endpoint == "/api/teams/t2/members":
                raise _http_status_error(403, f"https://example.com{endpoint}")
            for page in range(3):
                await asyncio.sleep(0.01)
                yield [{"id": f"{endpoint}#{page}"}]
            completed.append(endpoint)

        collected: list[list[dict[str, Any]]] = []
        with pytest.raises(
            OceanAbortException, match=r"/api/teams/t2/members: 403 Forbidden"
        ):
            await self._run_resync(
                monkeypatch,
                "/api/teams/{team_id}/members",
                [],
                fetch,
                collected,
                endpoint_batches=[
                    [
                        ("/api/teams/t1/members", {"team_id": "t1"}),
                        ("/api/teams/t2/members", {"team_id": "t2"}),
                        ("/api/teams/t3/members", {"team_id": "t3"}),
                    ],
                    [("/api/teams/t4/members", {"team_id": "t4"})],
                ],
                use_real_concurrency=True,
            )

        assert sorted(completed) == [
            "/api/teams/t1/members",
            "/api/teams/t3/members",
            "/api/teams/t4/members",
        ]
        assert sorted(item["id"] for batch in collected for item in batch) == [
            f"/api/teams/{team}/members#{page}"
            for team in ("t1", "t3", "t4")
            for page in range(3)
        ]
