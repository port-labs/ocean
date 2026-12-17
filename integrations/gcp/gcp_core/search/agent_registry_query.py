from typing import Any

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.utils.async_http import http_async_client

from gcp_core.helpers.access_token import AccessToken
from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT
from gcp_core.utils import CLOUD_PLATFORM_SCOPE

AGENT_REGISTRY_BASE_URL = "https://agentregistry.googleapis.com/v1"

_access_token = AccessToken(CLOUD_PLATFORM_SCOPE)

# agentregistry serves every collection from locations/global; a region answers 503.
AGENT_REGISTRY_LOCATION = "global"

# The API caps a page at 100: a request for 200 against the live skills collection
# returned 100 items and a nextPageToken.
AGENT_REGISTRY_PAGE_SIZE = 100


async def paginated_agent_registry_query(
    project_name: str,
    collection: str,
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None = None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """`collection` is both the URL segment and the key the items come back under.

    `project_name` is the project resource name, `projects/<number>`. The API accepts the
    project id equally and echoes whichever form it was asked with into every resource
    `name` it returns, so this choice sets the identifiers these kinds emit.

    `listing_filter` is evaluated server-side; an unknown field is rejected with a 400,
    which raises rather than silently listing everything.

    A failed page raises: these kinds are inventory, and an empty yield reads at the
    consumer as a project that holds nothing.
    """
    url = (
        f"{AGENT_REGISTRY_BASE_URL}/{project_name}"
        f"/locations/{AGENT_REGISTRY_LOCATION}/{collection}"
    )
    page_token: str | None = None
    page = 0

    while True:
        params: dict[str, Any] = {"pageSize": AGENT_REGISTRY_PAGE_SIZE}
        if listing_filter:
            params["filter"] = listing_filter
        if page_token:
            params["pageToken"] = page_token

        # Asked per page rather than once: the credential is cached, so this costs
        # nothing and a long listing never sends a token that expired mid-way.
        token = await _access_token.get()
        if not token:
            raise OceanAbortException(
                f"Could not obtain a Google access token for {CLOUD_PLATFORM_SCOPE}, "
                f"so {collection} cannot be read from {AGENT_REGISTRY_BASE_URL}"
            )

        async with rate_limiter:
            response = await http_async_client.get(
                url,
                headers={"Authorization": f"Bearer {token}"},
                params=params,
                timeout=DEFAULT_REQUEST_TIMEOUT,
            )
        response.raise_for_status()
        body = response.json()
        page += 1

        items = body.get(collection, [])
        if items:
            logger.info(
                f"Found {len(items)} {collection} on page {page} in {project_name}"
            )
            yield items
        else:
            logger.debug(f"No {collection} on page {page} in {project_name}")

        page_token = body.get("nextPageToken")
        if not page_token:
            logger.info(
                f"No more pages left for {collection} in {project_name}. "
                f"Query complete after {page} pages."
            )
            break
