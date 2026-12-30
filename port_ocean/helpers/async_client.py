from typing import Any
from collections.abc import AsyncGenerator

import httpx
from loguru import logger

from port_ocean.context.ocean import ocean
from port_ocean.helpers.ip_blocker import IPBlockerTransport
from port_ocean.helpers.retry import RetryConfig, RetryTransport
from port_ocean.helpers.ssl import resolve_verify_param
from port_ocean.helpers.stream import Stream
from port_ocean.identity_propagation.user_token import (
    UserTokenTransport,
    get_user_token,
)


class OceanAsyncClient(httpx.AsyncClient):
    """
    Wrapper around httpx.AsyncClient with Ocean retry transport and SaaS IP blocking.

    When ``verify`` is not passed, uses ``ocean.config.ssl.third_party`` (``OCEAN__SSL__THIRD_PARTY__*``).
    Pass ``verify`` explicitly to override (e.g. Port API uses ``ssl.port``).
    """

    def __init__(
        self,
        transport_class: type[RetryTransport] = RetryTransport,
        transport_kwargs: dict[str, Any] | None = None,
        retry_config: RetryConfig | None = None,
        **kwargs: Any,
    ):
        self._transport_kwargs = transport_kwargs
        self._transport_class = transport_class
        self._retry_config = retry_config
        if "verify" not in kwargs:
            kwargs["verify"] = resolve_verify_param(ocean.config.ssl.third_party)
        super().__init__(**kwargs)

    def _wrap_with_ip_blocker_if_needed(
        self, transport: httpx.AsyncBaseTransport
    ) -> httpx.AsyncBaseTransport:
        if ocean.config.disable_ip_outbound_blocker:
            return transport
        return IPBlockerTransport(
            wrapped=transport,
            trusted_hosts=ocean.config.trusted_outbound_hosts,
        )

    @staticmethod
    def _build_http_transport(**kwargs: Any) -> httpx.AsyncBaseTransport:
        transport = httpx.AsyncHTTPTransport(**kwargs)
        user_token = get_user_token()
        return UserTokenTransport(transport, user_token) if user_token else transport

    def _init_transport(  # type: ignore[override]
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        **kwargs: Any,
    ) -> httpx.AsyncBaseTransport:
        if transport is not None:
            transport = self._wrap_with_ip_blocker_if_needed(transport)
            return super()._init_transport(transport=transport, **kwargs)

        inner = self._transport_class(
            wrapped_transport=self._build_http_transport(**kwargs),
            retry_config=self._retry_config,
            logger=logger,
            **(self._transport_kwargs or {}),
        )
        return self._wrap_with_ip_blocker_if_needed(inner)

    def _init_proxy_transport(  # type: ignore[override]
        self, proxy: httpx.Proxy, **kwargs: Any
    ) -> httpx.AsyncBaseTransport:
        inner = self._transport_class(
            wrapped_transport=self._build_http_transport(proxy=proxy, **kwargs),
            retry_config=self._retry_config,
            logger=logger,
            **(self._transport_kwargs or {}),
        )
        return self._wrap_with_ip_blocker_if_needed(inner)

    async def get_stream(self, url: str, **kwargs: Any) -> Stream:
        req = self.build_request("GET", url, **kwargs)
        response = await self.send(req, stream=True)
        response.raise_for_status()
        return Stream(response)


class StreamingClientWrapper:
    def __init__(self, http_client: OceanAsyncClient):
        self._client = http_client

    async def stream_json(
        self,
        url: str,
        target_items_path: str,
        **kwargs: Any,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        A wrapper that provides a unified async generator interface for both streaming
        and non-streaming HTTP GET requests.

        :param url: The URL to request.
        :param target_items_path: A JMESPath string to extract the list of items
                                  from the JSON response (e.g., 'results'). The wrapper
                                  will automatically adapt this for the streaming parser.
        :param kwargs: Additional arguments for the HTTP request.
        """
        # ijson needs a path to the items inside the array, e.g., "results.item"
        streaming_path = f"{target_items_path}.item"
        stream_response = await self._client.get_stream(url, **kwargs)
        json_stream = stream_response.get_json_stream(target_items=streaming_path)
        async for items_batch in json_stream:
            yield items_batch
