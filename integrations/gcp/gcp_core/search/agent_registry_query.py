from typing import Any

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.utils.async_http import http_async_client
from pydantic import BaseModel, ConfigDict, Field

# PAGE_SIZE is 100, which is the documented maximum on both of these APIs as well as
# the SDK clients it was written for - aiplatform coerces anything above it and defaults
# to 10 when it is omitted.
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT, PAGE_SIZE
from gcp_core.utils import CLOUD_PLATFORM_SCOPE, _get_oauth_token

AGENT_REGISTRY_HOST = "https://agentregistry.googleapis.com/v1"

# Vertex agents live on the Agent Platform API, not the registry. `v1` and any location
# other than `global` both return 400, so neither is configurable.
AIPLATFORM_HOST = "https://aiplatform.googleapis.com/v1beta1"

# Both APIs serve these collections from `global` only. A region returns 200 with an
# empty body for mcpServers and 503 for skills, so a regional request looks like an
# empty estate rather than a rejection.
AGENT_REGISTRY_LOCATION = "global"


class CollectionPage(BaseModel):
    """The paging envelope both APIs wrap every collection in.

    The collection itself is keyed by its own name - `mcpServers`, `skills`, `agents` -
    so it cannot be a declared field and is read through `items`.

    Declaring `unreachable` means a response that spells it as anything but a list of
    strings now fails the kind rather than reaching the warning. That is the right way
    round for an inventory with a delete phase behind it - a shape we cannot read is not
    an empty estate - but it is stricter than the dict access it replaced, and the field
    has never been seen populated.
    """

    next_page_token: str | None = Field(None, alias="nextPageToken")
    unreachable: list[str] = []

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    def items(self, data_key: str) -> list[dict[str, Any]]:
        return (self.model_extra or {}).get(data_key) or []


async def resolve_agent_registry_token() -> str:
    """One token per run, not one per project.

    `_get_oauth_token` builds Application Default Credentials afresh on every call, so
    the credentials it returns are never valid and it always refreshes - about half a
    second each. Resolving inside the per-project generator would pay that once per
    project per kind. `gcp_core.audit_log` resolves its own token the same way.
    """
    token = await _get_oauth_token(CLOUD_PLATFORM_SCOPE)
    if not token:
        # Formatting None into the header sends the literal "Bearer None", which is a
        # 401, and Ocean's transport retries 401 by default.
        raise OceanAbortException(
            "Could not resolve Application Default Credentials for the Agent Registry"
        )
    return token


def build_url(host: str, project_name: str, collection: str) -> str:
    """A collection URL on either API.

    `project_name` is the `projects/{project}` form the project payload carries. Both
    the project id and the project number are accepted, and the response echoes back
    whichever was sent - which is why the identifier carries the project number.
    """
    return f"{host}/{project_name}/locations/{AGENT_REGISTRY_LOCATION}/{collection}"


async def paginated_agent_registry_query(
    url: str,
    data_key: str,
    token: str,
    params: dict[str, Any] | None = None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Pages a JSON collection on either API.

    `paginated_query` drives the Google SDK clients through `getattr(client, method)`
    and reads `response.next_page_token`, so it cannot reach a REST endpoint. This is
    the same loop against the JSON API, following `gcp_core.audit_log` for the request
    shape. The GET is retried by Ocean's transport without an opt-in extension, unlike
    the POST in that module.

    The token is resolved once per run by the resync handler and passed in, as
    `gcp_core.audit_log` does.

    :param url: the collection URL, from `build_url`.
    :param data_key: the response key holding the page, e.g. `mcpServers`.
    :param token: an OAuth token for `CLOUD_PLATFORM_SCOPE`.
    :param params: query parameters other than paging.
    """
    headers = {"Authorization": f"Bearer {token}"}
    page = 0
    page_token: str | None = None

    while True:
        query: dict[str, Any] = {**(params or {}), "pageSize": PAGE_SIZE}
        if page_token:
            query["pageToken"] = page_token

        response = await http_async_client.get(
            url,
            params=query,
            headers=headers,
            timeout=DEFAULT_REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        body = CollectionPage.model_validate(response.json())

        if body.unreachable:
            # Only `ListSkillsResponse` declares this. A 200 carrying it is a short
            # page, which is indistinguishable from a small estate once the generator
            # ends - and the delete phase would reconcile the difference away.
            logger.warning(
                f"Agent Registry could not reach {body.unreachable} while listing "
                f"{url}; this page may be incomplete"
            )

        items = body.items(data_key)
        if items:
            page += 1
            logger.info(f"Found {len(items)} items on page {page} of {url}")
            yield items
        else:
            logger.info(f"No items found on page {page} of {url}")

        page_token = body.next_page_token
        if not page_token:
            logger.info(
                f"No more pages left for {url}. Query complete after {page} pages."
            )
            return
