import typing
from typing import Any
from collections.abc import Callable, Coroutine

import httpx

from port_ocean.helpers.retry import RetryConfig, RetryTransport


class MendRetryTransport(RetryTransport):
    def __init__(
        self,
        wrapped_transport: httpx.BaseTransport | httpx.AsyncBaseTransport,
        token_refresher: (
            Callable[[], Coroutine[Any, Any, dict[str, str]]] | None
        ) = None,
        retry_config: RetryConfig | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(wrapped_transport, retry_config=retry_config, **kwargs)
        self._token_refresher = token_refresher

    async def before_retry_async(
        self,
        request: httpx.Request,
        response: httpx.Response | None,
        sleep_time: float,
        attempt: int,
    ) -> httpx.Request | None:
        if (
            self._token_refresher is None
            or response is None
            or response.status_code != 401
        ):
            return None
        fresh_headers = await self._token_refresher()
        fresh_lower = {k.lower(): v for k, v in fresh_headers.items()}

        try:
            content = request.content
        except httpx.RequestNotRead:
            if isinstance(request.stream, typing.AsyncIterable):
                await request.aread()
            else:
                request.read()
            content = request.content

        return httpx.Request(
            method=request.method,
            url=request.url,
            headers={**dict(request.headers), **fresh_lower},
            content=content,
            extensions=request.extensions,
        )
