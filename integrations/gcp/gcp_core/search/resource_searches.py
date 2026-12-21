import asyncio
import re
from collections.abc import AsyncIterator
from functools import partial
from typing import Any
import typing

from google.api_core.exceptions import NotFound, PermissionDenied
from httpx import ConnectError, HTTPError, HTTPStatusError, codes
from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.utils.async_iterators import (
    semaphore_async_iterator,
    stream_async_iterators_tasks,
)
from port_ocean.utils.cache import cache_iterator_result
from gcp_core.errors import (
    MissingPermissionError,
    ResourceNotFoundError,
    UnreachableLocationError,
)
from gcp_core.feed_event import FeedEvent
from gcp_core.utils import (
    EXTRA_ENGINE_FIELD,
    EXTRA_REVISION_FIELD,
    EXTRA_PROJECT_FIELD,
    get_current_resource_config,
    get_service_account_project_id,
    search_all_resources_qpm_per_project,
    AssetData,
    AssetTypesWithSpecialHandling,
    parse_protobuf_message,
    parse_protobuf_messages,
    parse_latest_resource_from_asset,
)
from gcp_core.search.collection_query import (
    paginated_collection_query,
    unavailable_api_reason,
)
from gcp_core.search.paginated_query import paginated_query, DEFAULT_REQUEST_TIMEOUT
from gcp_core.helpers.ratelimiter.base import MAXIMUM_CONCURRENT_REQUESTS
from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter
from gcp_core.helpers.retry.async_retry import async_retry
from gcp_core.clients import (
    get_asset_client,
    get_projects_client,
    get_folders_client,
    get_organizations_client,
    get_publisher_client,
    get_subscriber_client,
)

from asyncio import BoundedSemaphore
from gcp_core.overrides import ProtoConfig

DEFAULT_SEMAPHORE = BoundedSemaphore(MAXIMUM_CONCURRENT_REQUESTS)

MAX_CONCURRENT_ENGINES = 10
ENGINE_SEMAPHORE = BoundedSemaphore(MAX_CONCURRENT_ENGINES)

AGENT_REGISTRY_HOST = "agentregistry.googleapis.com"

LOCATION_PATTERN = re.compile(r"[a-z0-9-]+")

AIPLATFORM_ASSET_PREFIX = "//aiplatform.googleapis.com/"


async def search_all_resources(
    project_data: dict[str, Any], asset_type: str, **kwargs: Any
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for resources in search_all_resources_in_project(
        project_data, asset_type, **kwargs
    ):
        yield resources


async def search_all_resources_in_project(
    project: dict[str, Any],
    asset_type: str,
    semaphore: BoundedSemaphore,
    asset_name: str | None = None,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """
    List of supported assets: https://cloud.google.com/asset-inventory/docs/supported-asset-types
    Search for resources that the caller has ``cloudasset.assets.searchAllResources`` permission on within the project's scope.
    """

    def parse_asset_response(response: Any) -> list[dict[Any, Any]]:
        assets = typing.cast(list[AssetData], parse_protobuf_messages(response.results))
        latest_resources = []
        for asset in assets:
            try:
                latest_resources.append(
                    {
                        **parse_latest_resource_from_asset(asset),
                        EXTRA_PROJECT_FIELD: project,
                    }
                )
            except ResourceNotFoundError as e:
                logger.warning(
                    f"Skipping unparsable {asset_type} asset "
                    f"{asset.get('name') or asset.get('asset_type')!r} "
                    f"in project {project_name}: {e}"
                )
        return latest_resources

    async with semaphore:
        project_name = project["name"]
        logger.info(f"Searching all {asset_type}'s in project {project_name}")

        search_all_resources_request = {
            "scope": project_name,
            "asset_types": [asset_type],
            "read_mask": "*",
        }
        if asset_name:
            search_all_resources_request["query"] = f"name={asset_name}"

        async_assets_client = get_asset_client()
        try:
            async for assets in paginated_query(
                async_assets_client,
                "search_all_resources",
                search_all_resources_request,
                parse_asset_response,
                kwargs.get("rate_limiter"),
            ):
                yield assets

        except PermissionDenied as e:
            logger.error(
                f"Service account doesn't have permissions to search all resources within project {project_name} for kind {asset_type}. Error: {str(e.message)}"
            )
        except NotFound as e:
            logger.info(
                f"Couldn't perform search_all_resources on project {project_name} since it's deleted. Error: {str(e)}"
            )
        except Exception:
            logger.exception(
                f"Unexpected error while searching for {asset_type}'s in project {project_name}"
            )
            raise
        else:
            logger.info(
                f"Successfully searched all resources within project {project_name}"
            )


async def search_all_iam_policies_per_project(
    project: dict[str, Any],
    asset_types: list[str],
    semaphore: BoundedSemaphore,
    policy_query: str | None = None,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """
    Search the explicit IAM allow policies the caller has ``cloudasset.assets.searchAllIamPolicies``
    permission on within the project's scope. `asset_types` is a repeated request field, so every
    mapped asset type is covered by a single search per project.

    `PermissionDenied` is deliberately NOT swallowed here, unlike `search_all_resources_in_project`:
    grants drive deletion in Port, so yielding nothing on a failed lookup would make Ocean reconcile
    away every grant entity it holds for the project while reporting the resync successful.
    `iterate_per_project` defers the error so sibling projects still sync, but a deferred error
    stops Ocean's delete phase for every kind in the config, not just this one (`_resync_reconciliation`
    sums errors across all resources), so the permission has to hold on every project in scope.
    """
    async with semaphore:
        project_name = project["name"]
        logger.info(
            f"Searching IAM policies for {asset_types} in project {project_name}"
        )

        request: dict[str, Any] = {
            "scope": project_name,
            "asset_types": asset_types,
        }
        if policy_query:
            request["query"] = policy_query

        async_assets_client = get_asset_client()
        try:
            async for policies in paginated_query(
                async_assets_client,
                "search_all_iam_policies",
                request,
                lambda response: parse_protobuf_messages(response.results),
                kwargs.get("rate_limiter"),
            ):
                yield policies
        except NotFound as e:
            logger.info(
                f"Couldn't perform search_all_iam_policies on project {project_name} since it's deleted. Error: {str(e)}"
            )
        except PermissionDenied as e:
            logger.error(
                f"Service account doesn't have permissions to search IAM policies within project {project_name}. "
                f"Grant cloudasset.assets.searchAllIamPolicies on every project in scope. Error: {str(e.message)}"
            )
            raise
        except Exception:
            logger.exception(
                f"Unexpected error while searching IAM policies for {asset_types} in project {project_name}"
            )
            raise
        else:
            logger.info(
                f"Successfully searched all IAM policies within project {project_name}"
            )


def _asset_aliases(result: Any) -> list[str]:
    """Every identifier a feed event may use for this asset in place of the last segment of its name.

    additionalAttributes is absent entirely for types that do not alias, such as buckets and topics.
    Its `project` sibling holds the project number, which is how a feed names a project where
    searchAllResources names it by id. Every asset reports that number, so it is only an alias for
    the project itself: anywhere else it would match every asset of the type at once.
    """
    attributes = dict(result.additional_attributes or {})
    aliases = [value for value in attributes.values() if isinstance(value, str)]
    is_the_project = result.name.rsplit("/", 1)[-1] == attributes.get("projectId")
    if is_the_project and result.project:
        aliases.append(result.project.rsplit("/", 1)[-1])
    return aliases


async def search_asset_names_in_project(
    project_name: str,
    asset_type: str,
    search_term: str,
) -> list[dict[str, Any]]:
    """The assets of one type in a project whose indexed fields hold `search_term`.

    An IAM_POLICY feed event names a service account by its numeric `uniqueId` while
    `searchAllIamPolicies` names it by email, so a grant ingested from a feed event lands under a
    different identifier than the resync's unless the feed's name is translated through this.
    """
    # Free text, not `name=`: the feed's identifier is matched against every indexed field, where
    # `name=` only matches the canonical name and so never an alias. Quoted, because a resource
    # name's last segment may hold a `:` (a container image digest, say), which is query syntax
    # and 400s the request unquoted.
    return await _asset_names_in_project(
        project_name, asset_type, {"query": f'"{search_term}"'}
    )


async def list_asset_names_in_project(
    project_name: str,
    asset_type: str,
) -> list[dict[str, Any]]:
    """Every asset of one type in a project, however many that is.

    The whole listing is held in memory, so only for types a project holds few of: exactly one
    project, or its agent engines.
    """
    return await _asset_names_in_project(project_name, asset_type, {})


async def _asset_names_in_project(
    project_name: str,
    asset_type: str,
    query: dict[str, Any],
) -> list[dict[str, Any]]:
    """The name `searchAllResources` holds for each matching asset, with the aliases it answers to.

    Failures are deliberately not swallowed: they propagate out of the webhook processor and are
    logged there as a failed event, because an empty list is indistinguishable from "the project has
    no assets of this type" and would quietly ingest nothing.
    """

    def parse_names(response: Any) -> list[dict[str, Any]]:
        return [
            {
                "name": result.name,
                "aliases": _asset_aliases(result),
            }
            for result in response.results
        ]

    # Not resolve_request_controllers: that dispatches on the asset type, which is right where the
    # caller then hits that type's own API. This always calls searchAllResources on cloudasset, so
    # an asset type of Project or Topic would otherwise gate it on a quota for an API it never
    # touches, leaving the cloudasset limiter blind to this traffic.
    quota_project = get_service_account_project_id()
    rate_limiter = await search_all_resources_qpm_per_project.limiter(quota_project)
    semaphore = await search_all_resources_qpm_per_project.semaphore(quota_project)

    async with semaphore:
        logger.info(
            f"Searching {asset_type} names matching {query.get('query', 'anything')!r} "
            f"in project {project_name}"
        )
        assets: list[dict[str, Any]] = []
        async for batch in paginated_query(
            get_asset_client(),
            "search_all_resources",
            {
                "scope": project_name,
                "asset_types": [asset_type],
                "read_mask": "name,additionalAttributes,project",
                **query,
            },
            parse_names,
            rate_limiter,
        ):
            assets.extend(batch)
        return assets


async def list_all_topics_per_project(
    project: dict[str, Any], **kwargs: Any
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """
    This lists all Topics under a certain project.
    The Topics are handled specifically due to lacks of data in the asset itselfwithin the asset inventory - e.g. some properties missing.
    The listing is being done via the PublisherAsyncClient, ignoring state in assets inventory
    """
    async_publisher_client = get_publisher_client()
    project_name = project["name"]
    logger.info(
        f"Searching all {AssetTypesWithSpecialHandling.TOPIC}'s in project {project_name}"
    )
    try:
        async for topics in paginated_query(
            async_publisher_client,
            "list_topics",
            {"project": project_name},
            lambda response: parse_protobuf_messages(response.topics),
            kwargs.get("rate_limiter"),
        ):
            for topic in topics:
                topic[EXTRA_PROJECT_FIELD] = project
            yield topics
    except PermissionDenied as e:
        logger.error(
            f"Service account doesn't have permissions to list topics from project {project_name}. Error: {str(e.message)}"
        )
    except NotFound as e:
        logger.info(
            f"Couldn't perform list_topics on project {project_name} since it's deleted. Error: {str(e)}"
        )
    else:
        logger.info(f"Successfully listed all topics within project {project_name}")


async def list_all_subscriptions_per_project(
    project: dict[str, Any], **kwargs: Any
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """
    This lists all Topics under a certain project.
    The Subscriptions are handled specifically due to lacks of data in the asset itself within the asset inventory.
    The listing is being done via the PublisherAsyncClient, ignoring state in assets inventory
    """
    async_subscriber_client = get_subscriber_client()
    project_name = project["name"]
    logger.info(
        f"Searching all {AssetTypesWithSpecialHandling.SUBSCRIPTION}'s in project {project_name}"
    )
    try:
        async for subscriptions in paginated_query(
            async_subscriber_client,
            "list_subscriptions",
            {"project": project_name},
            lambda response: parse_protobuf_messages(response.subscriptions),
            kwargs.get("rate_limiter"),
        ):
            for subscription in subscriptions:
                subscription[EXTRA_PROJECT_FIELD] = project
            yield subscriptions
    except PermissionDenied as e:
        logger.error(
            f"Service account doesn't have permissions to list subscriptions from project {project_name}. Error: {str(e.message)}"
        )
    except NotFound as e:
        logger.info(
            f"Couldn't perform list_subscriptions on project {project_name} since it's deleted. Error: {str(e)}"
        )
    else:
        logger.info(
            f"Successfully listed all subscriptions within project {project_name}"
        )


async def _list_collection(
    project: dict[str, Any],
    kind: AssetTypesWithSpecialHandling,
    parent_url: str,
    collection: str,
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Stamps the project onto every item.

    A project with the API disabled or without billing is skipped rather than failed. Every
    other error is deferred by `iterate_per_project`: these kinds are inventory, and a
    listing that failed for any other reason reads at the consumer as a project that holds
    nothing.
    """
    try:
        async for items in paginated_collection_query(
            parent_url, collection, rate_limiter, listing_filter
        ):
            for item in items:
                item[EXTRA_PROJECT_FIELD] = project
            yield items
    except HTTPStatusError as error:
        if reason := unavailable_api_reason(error):
            logger.info(
                f"Skipping {kind}'s in {parent_url}: the API is unavailable to project "
                f"{project['name']} ({reason})"
            )
            return
        if error.response.status_code != codes.FORBIDDEN:
            raise
        permissions = get_current_resource_config().probe_permissions or ()
        raise MissingPermissionError(
            f"Google refused to list {collection} in {parent_url}. Grant the "
            f"integration's service account {', '.join(permissions)} on project "
            f"{project['name']} to sync {kind}"
        ) from error


async def _list_per_location(
    project: dict[str, Any],
    kind: AssetTypesWithSpecialHandling,
    collection: str,
    parent_urls: dict[str, str],
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    for location, parent_url in parent_urls.items():
        logger.info(f"Searching all {kind}'s in {parent_url}")
        try:
            async for items in _list_collection(
                project, kind, parent_url, collection, rate_limiter, listing_filter
            ):
                yield items
        except ConnectError as error:
            raise UnreachableLocationError(
                f"Could not connect to {error.request.url.host} to list {collection}. "
                f"Check that Google serves them in {location!r}, one of the locations "
                f"in the {kind} selector"
            ) from error


def _require_location(location: str) -> None:
    """A location becomes part of the host the access token is sent to."""
    if not LOCATION_PATTERN.fullmatch(location):
        raise OceanAbortException(f"{location!r} is not a Google Cloud location")


def _agent_registry_parent_url(project: dict[str, Any], location: str) -> str:
    """`project["name"]` is the project-number form, and the API names every resource it
    returns the same way."""
    _require_location(location)
    host = AGENT_REGISTRY_HOST
    if location != "global":
        host = f"agentregistry.{location}.rep.googleapis.com"
    return f"https://{host}/v1/{project['name']}/locations/{location}"


def _aiplatform_parent_url(resource_name: str) -> str:
    """Each aiplatform host serves one location and refuses a resource in any other."""
    location = resource_name.split("/")[3]
    _require_location(location)
    host = "aiplatform.googleapis.com"
    if location != "global":
        host = f"{location}-{host}"
    return f"https://{host}/v1beta1/{resource_name}"


async def list_all_registry_agents_per_project(
    project: dict[str, Any],
    rate_limiter: FixedWindowLimiter,
    locations: list[str],
    listing_filter: str | None = None,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for agents in _list_per_location(
        project,
        AssetTypesWithSpecialHandling.REGISTRY_AGENT,
        "agents",
        {
            location: _agent_registry_parent_url(project, location)
            for location in locations
        },
        rate_limiter,
        listing_filter,
    ):
        yield agents


async def list_all_mcp_servers_per_project(
    project: dict[str, Any],
    rate_limiter: FixedWindowLimiter,
    locations: list[str],
    listing_filter: str | None = None,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for servers in _list_per_location(
        project,
        AssetTypesWithSpecialHandling.MCP_SERVER,
        "mcpServers",
        {
            location: _agent_registry_parent_url(project, location)
            for location in locations
        },
        rate_limiter,
        listing_filter,
    ):
        yield servers


@cache_iterator_result()
async def _agent_engine_names(project_name: str) -> AsyncIterator[list[str]]:
    """The engines come from `list_asset_names_in_project` because it raises on a missing
    permission: an empty engine list would read as a project with nothing in it.
    """
    engines = await list_asset_names_in_project(
        project_name, AssetTypesWithSpecialHandling.REASONING_ENGINE
    )
    yield [engine["name"].removeprefix(AIPLATFORM_ASSET_PREFIX) for engine in engines]


async def _list_engine_collection(
    engine_name: str,
    project: dict[str, Any],
    kind: AssetTypesWithSpecialHandling,
    collection: str,
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Lists a collection that hangs off an engine, stamping each item with its engine."""
    try:
        async for items in _list_collection(
            project,
            kind,
            _aiplatform_parent_url(engine_name),
            collection,
            rate_limiter,
            listing_filter,
        ):
            for item in items:
                item[EXTRA_ENGINE_FIELD] = {"name": engine_name}
            yield items
    except HTTPStatusError as error:
        # Cloud Asset can still list an engine that was just deleted.
        if error.response.status_code != codes.NOT_FOUND:
            raise
        logger.info(f"Skipping {collection} of {engine_name}: the engine is gone")


async def _attach_latest_revision(
    runtime: dict[str, Any], rate_limiter: FixedWindowLimiter
) -> None:
    engine_name = runtime["name"].removeprefix(AIPLATFORM_ASSET_PREFIX)
    try:
        async with ENGINE_SEMAPHORE:
            revisions = [
                revision
                async for page in paginated_collection_query(
                    _aiplatform_parent_url(engine_name),
                    "runtimeRevisions",
                    rate_limiter,
                    items_key="reasoningEngineRuntimeRevisions",
                )
                for revision in page
            ]
    except HTTPError as error:
        logger.warning(
            f"Leaving the version of {engine_name} empty: its revisions could not be "
            f"read, which needs aiplatform.reasoningEngineRuntimeRevisions.list ({error})"
        )
        return
    if not revisions:
        return
    latest = max(
        revisions, key=lambda revision: int(revision["name"].rsplit("/", 1)[-1])
    )
    runtime[EXTRA_REVISION_FIELD] = {
        "id": latest["name"].rsplit("/", 1)[-1],
        "state": latest["state"],
    }


async def enrich_with_revisions(
    runtimes: list[dict[str, Any]],
    rate_limiter: FixedWindowLimiter,
    *,
    include_revisions: bool,
) -> None:
    """Attach each runtime's newest revision in place, under `__revision`.

    Enrichment, not inventory: a failed read leaves the version null and the runtime is
    still synced. Only the newest revision is kept, because every revision carries the
    whole deployment spec. Revisions come back newest first, but the API promises no
    order, so the newest is the highest number.
    """
    if not include_revisions:
        return
    await asyncio.gather(
        *(_attach_latest_revision(runtime, rate_limiter) for runtime in runtimes)
    )


async def _list_per_engine(
    project: dict[str, Any],
    kind: AssetTypesWithSpecialHandling,
    collection: str,
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    project_name = project["name"]
    try:
        async for engine_names in _agent_engine_names(project_name):
            logger.info(
                f"Searching {collection} of {len(engine_names)} agent engines "
                f"in {project_name}"
            )
            async for items in stream_async_iterators_tasks(
                *[
                    semaphore_async_iterator(
                        ENGINE_SEMAPHORE,
                        partial(
                            _list_engine_collection,
                            engine_name,
                            project,
                            kind,
                            collection,
                            rate_limiter,
                            listing_filter,
                        ),
                    )
                    for engine_name in engine_names
                ]
            ):
                yield items
    except NotFound as error:
        logger.info(
            f"Couldn't list agent engines on project {project_name} since it's deleted. Error: {error}"
        )


async def list_all_agent_sessions_per_project(
    project: dict[str, Any],
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None = None,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for sessions in _list_per_engine(
        project,
        AssetTypesWithSpecialHandling.AGENT_SESSION,
        "sessions",
        rate_limiter,
        listing_filter,
    ):
        yield sessions


async def list_all_agent_environments_per_project(
    project: dict[str, Any],
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None = None,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for environments in _list_per_engine(
        project,
        AssetTypesWithSpecialHandling.AGENT_ENVIRONMENT,
        "sandboxEnvironments",
        rate_limiter,
        listing_filter,
    ):
        for environment in environments:
            # How to connect to the running sandbox. Nothing in a catalog needs it.
            environment.pop("connectionInfo", None)
        yield environments


async def list_all_agent_skills_per_project(
    project: dict[str, Any],
    rate_limiter: FixedWindowLimiter,
    locations: list[str],
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for skills in _list_per_location(
        project,
        AssetTypesWithSpecialHandling.AGENT_SKILL,
        "skills",
        {
            location: _aiplatform_parent_url(f"{project['name']}/locations/{location}")
            for location in locations
        },
        rate_limiter,
        None,
    ):
        yield skills


async def list_all_agent_policies_per_project(
    project: dict[str, Any],
    rate_limiter: FixedWindowLimiter,
    locations: list[str],
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for policies in _list_per_location(
        project,
        AssetTypesWithSpecialHandling.AGENT_POLICY,
        "semanticGovernancePolicies",
        {
            location: _aiplatform_parent_url(f"{project['name']}/locations/{location}")
            for location in locations
        },
        rate_limiter,
        None,
    ):
        yield policies


async def list_all_agent_tasks_per_project(
    project: dict[str, Any],
    rate_limiter: FixedWindowLimiter,
    listing_filter: str | None = None,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Vertex AI agents live in `global` only, and so do their tasks."""
    async for tasks in _list_collection(
        project,
        AssetTypesWithSpecialHandling.AGENT_TASK,
        _aiplatform_parent_url(f"{project['name']}/locations/global"),
        "tasks",
        rate_limiter,
        listing_filter,
    ):
        yield tasks


@cache_iterator_result()
async def search_all_projects(query: str | None = None) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Every project the caller has `resourcemanager.projects.get` on.

    `query` is the server-side filter documented for `searchProjects`, e.g.
    `state:ACTIVE`: https://cloud.google.com/resource-manager/reference/rest/v3/projects/search
    The cache keys on the arguments, so a filtered listing and an unfiltered one are
    held separately rather than shadowing each other.
    """
    logger.info(f"Searching projects with query {query!r}")
    projects_client = get_projects_client()
    request: dict[str, Any] = {"query": query} if query else {}
    async for projects in paginated_query(
        projects_client,
        "search_projects",
        request,
        lambda response: parse_protobuf_messages(response.projects),
    ):
        yield projects


async def search_all_folders() -> ASYNC_GENERATOR_RESYNC_TYPE:
    logger.info("Searching folders")
    folders_client = get_folders_client()
    async for folders in paginated_query(
        folders_client,
        "search_folders",
        {},
        lambda response: parse_protobuf_messages(response.folders),
    ):
        yield folders


async def search_all_organizations() -> ASYNC_GENERATOR_RESYNC_TYPE:
    logger.info("Searching organizations")
    organizations_client = get_organizations_client()
    async for organizations in paginated_query(
        organizations_client,
        "search_organizations",
        {},
        lambda response: parse_protobuf_messages(response.organizations),
    ):
        yield organizations


async def get_single_project(
    project_name: str,
    rate_limiter: FixedWindowLimiter,
    semaphore: BoundedSemaphore,
    config: ProtoConfig,
) -> RAW_ITEM:
    projects_client = get_projects_client()
    async with semaphore:
        async with rate_limiter:
            logger.debug(
                f"Executing get_single_project. Current rate limit: {rate_limiter.max_rate} requests per {rate_limiter.time_period} seconds."
            )
            result: RAW_ITEM = parse_protobuf_message(
                await projects_client.get_project(name=project_name, retry=async_retry),
                config,
            )
    return result


async def get_single_folder(folder_name: str, config: ProtoConfig) -> RAW_ITEM:
    folders_client = get_folders_client()
    return parse_protobuf_message(
        await folders_client.get_folder(
            name=folder_name, timeout=DEFAULT_REQUEST_TIMEOUT
        ),
        config,
    )


async def get_single_organization(
    organization_name: str, config: ProtoConfig
) -> RAW_ITEM:
    organizations_client = get_organizations_client()
    return parse_protobuf_message(
        await organizations_client.get_organization(
            name=organization_name, timeout=DEFAULT_REQUEST_TIMEOUT
        ),
        config,
    )


async def get_single_topic(
    topic_id: str,
    config: ProtoConfig,
) -> RAW_ITEM:
    """
    The Topics are handled specifically due to lacks of data in the asset itself within the asset inventory- e.g. some properties missing.
    Here the PublisherAsyncClient is used, ignoring state in assets inventory
    """
    async_publisher_client = get_publisher_client()
    return parse_protobuf_message(
        await async_publisher_client.get_topic(
            topic=topic_id, timeout=DEFAULT_REQUEST_TIMEOUT
        ),
        config,
    )


async def get_single_subscription(
    subscription_id: str,
    config: ProtoConfig,
) -> RAW_ITEM:
    """
    Subscriptions are handled specifically due to lacks of data in the asset itself within the asset inventory- e.g. some properties missing.
    Here the SubscriberAsyncClient is used, ignoring state in assets inventory
    """
    async_subscriber_client = get_subscriber_client()
    return parse_protobuf_message(
        await async_subscriber_client.get_subscription(
            subscription=subscription_id, timeout=DEFAULT_REQUEST_TIMEOUT
        ),
        config,
    )


async def search_single_resource(
    project: dict[str, Any], asset_kind: str, asset_name: str
) -> RAW_ITEM:
    try:
        resource = [
            resources
            async for resources in search_all_resources_in_project(
                project,
                asset_kind,
                DEFAULT_SEMAPHORE,
                asset_name,
            )
        ][0][0]
    except IndexError:
        raise ResourceNotFoundError(
            f"Found no asset named {asset_name} with type {asset_kind}"
        )
    return resource


async def feed_event_to_resource(
    asset_type: str,
    asset_name: str,
    project_id: str,
    feed_event: FeedEvent,
    project_rate_limiter: FixedWindowLimiter,
    project_semaphore: BoundedSemaphore,
    config: ProtoConfig,
) -> RAW_ITEM:
    resource = None
    if feed_event.deleted:
        resource = feed_event.prior_asset.resource_data
        resource[EXTRA_PROJECT_FIELD] = await get_single_project(
            project_id, project_rate_limiter, project_semaphore, config
        )
    else:
        match asset_type:
            case AssetTypesWithSpecialHandling.TOPIC:
                topic_name = asset_name.replace("//pubsub.googleapis.com/", "")
                resource = await get_single_topic(topic_name, config)
                resource[EXTRA_PROJECT_FIELD] = await get_single_project(
                    project_id, project_rate_limiter, project_semaphore, config
                )
            case AssetTypesWithSpecialHandling.SUBSCRIPTION:
                topic_name = asset_name.replace("//pubsub.googleapis.com/", "")
                resource = await get_single_subscription(topic_name, config)
                resource[EXTRA_PROJECT_FIELD] = await get_single_project(
                    project_id, project_rate_limiter, project_semaphore, config
                )
            case AssetTypesWithSpecialHandling.FOLDER:
                folder_id = asset_name.replace(
                    "//cloudresourcemanager.googleapis.com/", ""
                )
                resource = await get_single_folder(folder_id, config)
            case AssetTypesWithSpecialHandling.ORGANIZATION:
                organization_id = asset_name.replace(
                    "//cloudresourcemanager.googleapis.com/", ""
                )
                resource = await get_single_organization(organization_id, config)
            case AssetTypesWithSpecialHandling.PROJECT:
                resource = await get_single_project(
                    project_id, project_rate_limiter, project_semaphore, config
                )
            case _:
                resource = feed_event.asset.resource_data
                resource[EXTRA_PROJECT_FIELD] = await get_single_project(
                    project_id, project_rate_limiter, project_semaphore, config
                )
    return resource
