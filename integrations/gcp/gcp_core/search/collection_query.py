from typing import Any

from httpx import HTTPStatusError, codes
from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.utils.async_http import http_async_client

from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT
from gcp_core.utils import CLOUD_PLATFORM_SCOPE, cloud_platform_token

# The cap aiplatform documents. agentregistry documents none, but returns no more than this.
COLLECTION_PAGE_SIZE = 100

# Reasons an API answers nothing for a project, whoever is asking.
UNAVAILABLE_API_REASONS = {"SERVICE_DISABLED", "BILLING_DISABLED"}


def unavailable_api_reason(error: HTTPStatusError) -> str | None:
    """A 403 is `PERMISSION_DENIED` whether the API is off, the project is unbilled or the
    caller lacks the grant, so only the error reason separates a project that cannot hold
    these resources from one whose listing is being refused.
    """
    if error.response.status_code != codes.FORBIDDEN:
        return None
    try:
        details = error.response.json()["error"]["details"]
    except (ValueError, KeyError):
        return None
    return next(
        (
            detail["reason"]
            for detail in details
            if detail.get("reason") in UNAVAILABLE_API_REASONS
        ),
        None,
    )


async def paginated_collection_query(
    parent_url: str,
    collection: str,
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None = None,
    items_key: str | None = None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Pages a Google REST collection that Cloud Asset does not serve.

    `collection` is the URL segment, and also the key the items come back under unless
    `items_key` names another.

    A failed page raises: these kinds are inventory, and an empty yield reads at the
    consumer as a project that holds nothing.
    """
    token = await cloud_platform_token.get()
    if not token:
        raise OceanAbortException(
            f"Could not obtain a Google access token for {CLOUD_PLATFORM_SCOPE}, "
            f"so {collection} cannot be read from {parent_url}"
        )

    url = f"{parent_url}/{collection}"
    headers = {"Authorization": f"Bearer {token}"}
    page_token: str | None = None
    page = 0

    while True:
        params: dict[str, Any] = {"pageSize": COLLECTION_PAGE_SIZE}
        if listing_filter:
            params["filter"] = listing_filter
        if page_token:
            params["pageToken"] = page_token

        async with rate_limiter:
            response = await http_async_client.get(
                url, headers=headers, params=params, timeout=DEFAULT_REQUEST_TIMEOUT
            )
        response.raise_for_status()
        body = response.json()
        page += 1

        items = body.get(items_key or collection, [])
        if items:
            logger.info(
                f"Found {len(items)} {collection} on page {page} in {parent_url}"
            )
            yield items
        else:
            logger.debug(f"No {collection} on page {page} in {parent_url}")

        page_token = body.get("nextPageToken")
        if not page_token:
            logger.debug(
                f"No more pages left for {collection} in {parent_url}. "
                f"Query complete after {page} pages."
            )
            break
