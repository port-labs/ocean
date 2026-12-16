import asyncio
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.utils.async_http import http_async_client
from pydantic import BaseModel, ConfigDict, Field

from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter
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


class CollectionQuery(BaseModel):
    """The query parameters a collection listing accepts beyond paging.

    `mcpServers`, both `agents` collections and `skills` all document and honour
    `filter` - `displayName="bigquery.googleapis.com"` narrows 17 servers to 1 - but
    only `gcpAgentSkill` exposes a selector for it, matching the agent kinds shipped by
    litellm and Foundry, none of which expose a server-side filter.
    """

    filter: str | None = None

    def as_params(self) -> dict[str, Any]:
        """Blank reads as no filter.

        A whitespace-only value is a 400 `invalid filter: unsupported expression type`,
        which is neither retried nor caught by the listers, so it would fail the kind in
        every project rather than doing nothing.
        """
        narrowed = (self.filter or "").strip()
        return {"filter": narrowed} if narrowed else {}


class CollectionPage(BaseModel):
    """The paging envelope both APIs wrap every collection in.

    The collection itself is keyed by its own name - `mcpServers`, `skills`, `agents` -
    so it cannot be a declared field and is read through `items`.
    """

    next_page_token: str | None = Field(None, alias="nextPageToken")
    unreachable: list[str] = []

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    def items(self, data_key: str) -> list[dict[str, Any]]:
        return (self.model_extra or {}).get(data_key) or []


class AgentRegistryToken:
    """A bearer token that re-mints itself before it can expire.

    `_get_oauth_token` rebuilds Application Default Credentials on every call, measured
    at 0.94s median, so a token cannot be minted per request. Holding one string for the
    whole run does not work either: Google access tokens last an hour and an org-wide
    resync can outlive that, after which every request 401s and the retry carries the
    same dead token. So it is held and replaced inside the hour, the shape
    `GitHubToken.is_expired` uses.

    The lock keeps the ten concurrent projects of one fan-out from minting at once.
    """

    # Chosen, not measured: Google documents a one-hour lifetime, leaving ten minutes.
    _REFRESH_AFTER = timedelta(minutes=50)

    def __init__(self) -> None:
        self._token: str | None = None
        self._minted_at: datetime | None = None
        self._lock = asyncio.Lock()

    def _is_fresh(self) -> bool:
        if self._minted_at is None:
            return False
        return datetime.now(UTC) - self._minted_at < self._REFRESH_AFTER

    async def __call__(self) -> str:
        async with self._lock:
            if (cached := self._token) is not None and self._is_fresh():
                return cached
            token = await _get_oauth_token(CLOUD_PLATFORM_SCOPE)
            if not token:
                raise OceanAbortException(
                    "Could not resolve Application Default Credentials for the "
                    "Agent Registry"
                )
            self._token = token
            self._minted_at = datetime.now(UTC)
            return token


async def resolve_agent_registry_token() -> AgentRegistryToken:
    """A token holder for one run, minted now so a bad credential fails before the
    fan-out starts rather than once per project."""
    holder = AgentRegistryToken()
    await holder()
    return holder


def build_url(host: str, project_name: str, collection: str) -> str:
    """A collection URL, against whichever of the two APIs `host` names.

    `project_name` goes through as the project payload carries it, which is
    `projects/<number>` from `search_projects`. Both APIs accept either form but differ
    in what they return: Agent Registry echoes whichever was sent, Agent Platform always
    answers with the number. Sending the number makes them agree, so every identifier of
    these kinds is number-form - the form the `mcpServers` relation normalises an
    agent's own spelling onto.
    """
    return f"{host}/{project_name}/locations/{AGENT_REGISTRY_LOCATION}/{collection}"


async def paginated_agent_registry_query(
    url: str,
    data_key: str,
    token: AgentRegistryToken,
    query: CollectionQuery | None = None,
    rate_limiter: FixedWindowLimiter | None = None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Pages a JSON collection on either API.

    `paginated_query` drives the Google SDK clients through `getattr(client, method)`
    and reads `response.next_page_token`, so it cannot reach a REST endpoint. This is
    the same loop against the JSON API, following `gcp_core.audit_log` for the request
    shape. Ocean's transport retries this GET without the opt-in extension that
    module's POST needs.

    :param url: the collection URL, from `build_url`.
    :param data_key: the response key holding the page, e.g. `mcpServers`.
    :param token: a token holder for `CLOUD_PLATFORM_SCOPE`, re-read every request so a
        run longer than the token's hour keeps working.
    :param query: query parameters other than paging.
    :param rate_limiter: paces requests against the project's published quota, as
        `paginated_query` does for the SDK-backed kinds. `nullcontext` rather than that
        function's branch, because the request here is six lines and duplicating it to
        avoid a context manager is the worse trade.
    """
    page = 0
    page_token: str | None = None
    base_params = (query or CollectionQuery()).as_params()

    while True:
        request_params: dict[str, Any] = {**base_params, "pageSize": PAGE_SIZE}
        if page_token:
            request_params["pageToken"] = page_token

        async with rate_limiter or nullcontext():
            response = await http_async_client.get(
                url,
                params=request_params,
                headers={"Authorization": f"Bearer {await token()}"},
                timeout=DEFAULT_REQUEST_TIMEOUT,
            )
        response.raise_for_status()
        body = CollectionPage.model_validate(response.json())

        if body.unreachable:
            raise OceanAbortException(
                f"Agent Registry could not reach {body.unreachable} while listing "
                f"{url}, so the listing is incomplete"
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
