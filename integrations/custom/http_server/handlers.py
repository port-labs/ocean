"""
Handlers for HTTP Server integration.

Provides pagination handlers using strategy pattern.
"""

from typing import Any
from collections.abc import Callable, Awaitable
from collections.abc import AsyncGenerator as AsyncGenType

import httpx
from loguru import logger

from http_server.helpers.utils import resolve_next_link_url

_OFFSET_LIST_ENVELOPE_KEYS = ("data", "items", "results", "content")

# ============================================================================
# Pagination Handlers
# ============================================================================


def _dict_response_has_next(
    response_data: dict[str, Any],
    config: dict[str, Any],
    get_nested_value: Callable[[dict[str, Any], str], Any],
    *,
    default_has_next: Callable[[dict[str, Any]], bool],
) -> bool:
    """Determine whether more pages exist. Precedence:

    - has_more_path: truthy resolved value means continue.
    - last_page_path: truthy resolved value means stop (inverted).
    - default_has_next: handler-specific heuristic fallback.

    None (missing field) at any path falls through to the next check.
    """
    has_more_path = config.get("has_more_path", "")
    last_page_path = config.get("last_page_path", "")

    if has_more_path:
        value = get_nested_value(response_data, has_more_path)
        if value is not None:
            return bool(value)

    if last_page_path:
        value = get_nested_value(response_data, last_page_path)
        if value is not None:
            return not bool(value)

    return default_has_next(response_data)


class PaginationHandler:
    """Base class for pagination handlers"""

    def __init__(
        self,
        client: httpx.AsyncClient,
        config: dict[str, Any],
        extract_items_fn: Callable[[Any], list[dict[str, Any]]],
        make_request_fn: Callable[
            [
                str,
                str,
                dict[str, Any] | None,
                dict[str, str],
                dict[str, Any] | None,
            ],
            Awaitable[httpx.Response],
        ],
        get_nested_value_fn: Callable[[dict[str, Any], str], Any],
    ) -> None:
        self.client = client
        self.config = config
        self.extract_items = extract_items_fn
        self.make_request = make_request_fn
        self.get_nested_value = get_nested_value_fn
        self.page_size = int(config.get("page_size", 100))

    async def fetch_all(
        self,
        url: str,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str],
        body: dict[str, Any] | None = None,
    ) -> AsyncGenType[list[dict[str, Any]], None]:
        """Fetch all pages - override in subclasses"""
        raise NotImplementedError
        yield  # Make this actually a generator for type checking


class NonePagination(PaginationHandler):
    """No pagination - single request"""

    async def fetch_all(
        self,
        url: str,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str],
        body: dict[str, Any] | None = None,
    ) -> AsyncGenType[list[dict[str, Any]], None]:
        response = await self.make_request(url, method, params, headers, body)
        response_data = response.json()
        # Yield raw response as single-item batch for Ocean's data_path extraction
        yield [response_data]


class PagePagination(PaginationHandler):
    """Page/size pagination with configurable response paths"""

    async def fetch_all(
        self,
        url: str,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str],
        body: dict[str, Any] | None = None,
    ) -> AsyncGenType[list[dict[str, Any]], None]:
        page_param = self.config.get("pagination_param", "page")
        size_param = self.config.get("size_param", "size")
        start_page = int(self.config.get("start_page", 1))

        page = start_page

        def _page_default_has_next(data: dict[str, Any]) -> bool:
            return (
                data.get("next_page") is not None
                or data.get("next") is not None
                or data.get("hasMore", False)
            )

        while True:
            current_params = {
                **params,
                page_param: page,
                size_param: self.page_size,
            }

            response = await self.make_request(
                url, method, current_params, headers, body
            )
            response_data = response.json()

            # Yield raw response as single-item batch
            yield [response_data]

            # Check for next page
            if isinstance(response_data, dict):
                has_next = _dict_response_has_next(
                    response_data,
                    self.config,
                    self.get_nested_value,
                    default_has_next=_page_default_has_next,
                )
                if not has_next:
                    break
            else:
                # For list responses, check if we got a full page
                if (
                    isinstance(response_data, list)
                    and len(response_data) < self.page_size
                ):
                    break

            page += 1


def _offset_default_has_next(
    response_data: dict[str, Any],
    config: dict[str, Any],
    get_nested_value: Callable[[dict[str, Any], str], Any],
    *,
    offset: int,
    page_size: int,
    initial_offset: int,
) -> bool:
    """Offset-specific stop heuristics after has_more_path / last_page_path.

    - total_count_path: continue while the next offset is still in range
      (``offset + page_size < total + initial_offset`` so 0-based and 1-based
      starts both cover the last item)
    - has_more / hasMore keys when present
    - common list envelopes (data/items/results/content): continue on full page
    - otherwise stop (never default to True forever)
    """
    total_count_path = config.get("total_count_path", "")
    if total_count_path:
        total = get_nested_value(response_data, total_count_path)
        if total is not None:
            try:
                return offset + page_size < int(total) + initial_offset
            except (TypeError, ValueError):
                logger.warning(
                    "Offset pagination stopping after this page: "
                    f"totalCountPath '{total_count_path}' resolved to a "
                    f"non-numeric value ({total!r}). Configure hasMorePath "
                    "or a numeric totalCountPath to control paging."
                )
                return False

    if "has_more" in response_data:
        return bool(response_data["has_more"])
    if "hasMore" in response_data:
        return bool(response_data["hasMore"])

    for key in _OFFSET_LIST_ENVELOPE_KEYS:
        value = response_data.get(key)
        if isinstance(value, list):
            return len(value) >= page_size

    if response_data:
        logger.warning(
            "Offset pagination stopping after this page: response has no "
            f"recognised list envelope among {_OFFSET_LIST_ENVELOPE_KEYS} "
            "and no has_more/hasMore flag. Configure hasMorePath or "
            "totalCountPath so paging does not silently stop at page 1."
        )
    return False


class OffsetPagination(PaginationHandler):
    """Offset/limit pagination with configurable response paths.

    ``pagination_placement`` controls where the offset and page size are sent:
    ``query`` (default) uses query parameters; ``body`` merges them into the
    JSON request body for non-GET methods. GET requests always use query
    parameters so servers that ignore bodies cannot loop forever. Offset is
    sent on every page (including the first), starting at ``initial_offset``
    (default 0).
    """

    async def fetch_all(
        self,
        url: str,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str],
        body: dict[str, Any] | None = None,
    ) -> AsyncGenType[list[dict[str, Any]], None]:
        offset_param = self.config.get("pagination_param", "offset")
        limit_param = self.config.get("size_param", "limit")
        placement = self.config.get("pagination_placement", "query")
        # Body placement needs a JSON object to merge into; arrays/scalars fall
        # back to query params so dict(body) cannot crash.
        use_body_placement = (
            placement == "body"
            and method.upper() != "GET"
            and (body is None or isinstance(body, dict))
        )
        try:
            initial_offset = int(self.config.get("initial_offset", 0))
        except (TypeError, ValueError):
            logger.warning(
                "Invalid initial_offset "
                f"({self.config.get('initial_offset')!r}); defaulting to 0"
            )
            initial_offset = 0
        offset = initial_offset

        while True:
            current_params: dict[str, Any] | None
            current_body: dict[str, Any] | None
            if use_body_placement:
                current_params = dict(params) if params else {}
                body_payload = dict(body) if isinstance(body, dict) else {}
                body_payload[offset_param] = offset
                body_payload[limit_param] = self.page_size
                current_body = body_payload
            else:
                current_params = {
                    **params,
                    offset_param: offset,
                    limit_param: self.page_size,
                }
                current_body = body

            response = await self.make_request(
                url, method, current_params, headers, current_body
            )
            response_data = response.json()

            # Yield raw response as single-item batch
            yield [response_data]

            # Check if there are more pages
            if isinstance(response_data, dict):
                current_offset = offset

                def _default_has_next(
                    data: dict[str, Any],
                    *,
                    _offset: int = current_offset,
                ) -> bool:
                    return _offset_default_has_next(
                        data,
                        self.config,
                        self.get_nested_value,
                        offset=_offset,
                        page_size=self.page_size,
                        initial_offset=initial_offset,
                    )

                if not _dict_response_has_next(
                    response_data,
                    self.config,
                    self.get_nested_value,
                    default_has_next=_default_has_next,
                ):
                    break
            else:
                # For list responses, check if we got a full page
                if (
                    isinstance(response_data, list)
                    and len(response_data) < self.page_size
                ):
                    break

            offset += self.page_size


class CursorPagination(PaginationHandler):
    """Cursor-based pagination with configurable response paths.

    ``pagination_placement`` controls where the cursor and page size are sent:
    ``query`` (default) uses query parameters; ``body`` merges them into the
    JSON request body for non-GET methods. GET requests always use query
    parameters so servers that ignore bodies cannot loop forever. When using
    body placement, the cursor field is omitted on the first page and set only
    after a cursor is extracted. Pagination also stops if the next cursor
    repeats the previous one.
    """

    async def fetch_all(
        self,
        url: str,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str],
        body: dict[str, Any] | None = None,
    ) -> AsyncGenType[list[dict[str, Any]], None]:
        cursor_param = self.config.get("pagination_param", "cursor")
        limit_param = self.config.get("size_param", "limit")
        cursor_path = self.config.get("cursor_path", "")
        has_more_path = self.config.get("has_more_path", "")
        placement = self.config.get("pagination_placement", "query")
        use_body_placement = (
            placement == "body"
            and method.upper() != "GET"
            and (body is None or isinstance(body, dict))
        )

        cursor = None

        while True:
            current_params: dict[str, Any] | None
            current_body: dict[str, Any] | None
            if use_body_placement:
                current_params = dict(params) if params else {}
                body_payload = dict(body) if isinstance(body, dict) else {}
                body_payload[limit_param] = self.page_size
                if cursor:
                    body_payload[cursor_param] = cursor
                current_body = body_payload
            else:
                current_params = {**params, limit_param: self.page_size}
                if cursor:
                    current_params[cursor_param] = cursor
                current_body = body

            response = await self.make_request(
                url, method, current_params, headers, current_body
            )
            response_data = response.json()

            # Yield raw response as single-item batch
            yield [response_data]

            # For dict responses, extract cursor and check has_more
            if isinstance(response_data, dict):
                # Extract cursor
                next_cursor = None
                if cursor_path:
                    next_cursor = self.get_nested_value(response_data, cursor_path)
                else:
                    next_cursor = (
                        response_data.get("next_cursor")
                        or response_data.get("cursor")
                        or response_data.get("meta", {}).get("after_cursor")
                        or response_data.get("links", {}).get("next")
                    )

                # Check has_more
                has_more = False
                if has_more_path:
                    has_more = self.get_nested_value(response_data, has_more_path)
                else:
                    has_more = response_data.get(
                        "has_more",
                        response_data.get(
                            "hasMore",
                            response_data.get("meta", {}).get("has_more", False),
                        ),
                    )

                # Stop if no more pages or the cursor did not advance
                if not next_cursor or not has_more or next_cursor == cursor:
                    break

                # Update cursor for next iteration
                cursor = next_cursor
            else:
                # List response - no more pagination
                break


class NextLinkPagination(PaginationHandler):
    """URL-based pagination for APIs that return a next-page URL.

    Absolute next links are requested as-is. Relative next links are resolved
    against the integration base URL (not RFC urljoin against the current URL).
    Query parameters for follow-up pages are embedded in the next link.
    """

    async def fetch_all(
        self,
        url: str,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str],
        body: dict[str, Any] | None = None,
    ) -> AsyncGenType[list[dict[str, Any]], None]:
        next_link_path = self.config.get("next_link_path", "@odata.nextLink")
        base_url = self.config.get("base_url", "")

        current_url = url
        current_params: dict[str, Any] | None = params

        while True:
            response = await self.make_request(
                current_url, method, current_params, headers, body
            )
            response_data = response.json()

            yield [response_data]

            next_url = None
            if isinstance(response_data, dict):
                if next_link_path in response_data:
                    next_url = response_data[next_link_path]
                elif "." in next_link_path:
                    next_url = self.get_nested_value(response_data, next_link_path)

            if not next_url:
                break

            current_url = resolve_next_link_url(
                next_url, base_url, current_url=current_url
            )
            current_params = None


class HeaderLinkPagination(PaginationHandler):
    """Pagination using RFC 5988 Link header.

    Uses httpx's built-in response.links property to parse Link headers.
    Absolute next links are requested as-is. Relative next links are resolved
    against the integration base URL (same rules as next_link pagination).
    The first request uses the configured method, params, and body. When
    ``header_link_follow_up_get`` is enabled, follow-up requests use GET with
    no body or query params (for APIs such as Snowflake SQL API partitions).

    Example Link header:
        Link: <https://api.example.com/items?page=2>; rel="next",
              <https://api.example.com/items?page=10>; rel="last"
    """

    async def fetch_all(
        self,
        url: str,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str],
        body: dict[str, Any] | None = None,
    ) -> AsyncGenType[list[dict[str, Any]], None]:
        link_rel = self.config.get("header_link_rel", "next")
        base_url = self.config.get("base_url", "")
        follow_up_get = bool(self.config.get("header_link_follow_up_get", False))

        current_url = url
        current_method = method
        current_params: dict[str, Any] | None = params
        current_body: dict[str, Any] | None = body

        while True:
            response = await self.make_request(
                current_url, current_method, current_params, headers, current_body
            )
            response_data = response.json()

            yield [response_data]

            next_url = response.links.get(link_rel, {}).get("url")

            if not next_url:
                break

            current_url = resolve_next_link_url(
                next_url, base_url, current_url=current_url
            )
            current_params = None
            if follow_up_get:
                current_method = "GET"
                current_body = None
            else:
                current_method = method
                current_body = body


# Registry of available pagination handlers
PAGINATION_HANDLERS = {
    "none": NonePagination,
    "page": PagePagination,
    "offset": OffsetPagination,
    "cursor": CursorPagination,
    "next_link": NextLinkPagination,
    "header_link": HeaderLinkPagination,
}


def get_pagination_handler(
    pagination_type: str,
    client: httpx.AsyncClient,
    config: dict[str, Any],
    extract_items_fn: Callable[[Any], list[dict[str, Any]]],
    make_request_fn: Callable[
        [str, str, dict[str, Any] | None, dict[str, str], dict[str, Any] | None],
        Awaitable[httpx.Response],
    ],
    get_nested_value_fn: Callable[[dict[str, Any], str], Any],
) -> PaginationHandler:
    """Get the appropriate pagination handler"""
    handler_class = PAGINATION_HANDLERS.get(pagination_type, NonePagination)
    return handler_class(
        client, config, extract_items_fn, make_request_fn, get_nested_value_fn
    )
