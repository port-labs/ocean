from typing import Any
from urllib.parse import urlparse
import typing

import httpx
from google.api_core.exceptions import NotFound, PermissionDenied
from pydantic import BaseModel
from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from port_ocean.utils.cache import cache_iterator_result
from gcp_core.errors import ResourceNotFoundError
from gcp_core.feed_event import FeedEvent
from gcp_core.utils import (
    EXTRA_PROJECT_FIELD,
    get_service_account_project_id,
    search_all_resources_qpm_per_project,
    AssetData,
    AssetTypesWithSpecialHandling,
    parse_protobuf_message,
    parse_protobuf_messages,
    parse_latest_resource_from_asset,
)
from gcp_core.search.paginated_query import paginated_query, DEFAULT_REQUEST_TIMEOUT
from gcp_core.search.agent_registry_query import (
    AGENT_REGISTRY_HOST,
    AgentRegistryToken,
    CollectionQuery,
    build_url,
    paginated_agent_registry_query,
)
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

    Only for types whose population is bounded by the scope: a project scope holds exactly one
    project, where listing any other type could be thousands of assets paged 100 at a time.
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


class _GoogleErrorDetail(BaseModel):
    """One entry of `error.details[]`. Only `reason` is read."""

    reason: str | None = None


class _GoogleError(BaseModel):
    message: str = ""
    details: list[_GoogleErrorDetail] = []


class _GoogleErrorEnvelope(BaseModel):
    """A Google JSON error body, narrowed to the one field that decides behaviour."""

    error: _GoogleError = _GoogleError()


def _rejection_detail(rejection: httpx.HTTPStatusError) -> tuple[str, str]:
    """The `reason` from `error.details[]` and Google's own `error.message`.

    Several situations arrive as 403 and the status code cannot tell them apart. The
    message is the actionable half - a disabled API names the console page that enables
    it, a rejected filter names the field - so it is logged rather than replaced with
    wording of ours. A body that is not Google-shaped reads as empty rather than
    raising, because this runs inside the handler deciding what to do with it.
    """
    try:
        envelope = _GoogleErrorEnvelope.model_validate(rejection.response.json())
    except ValueError:
        return "", ""
    reason = next(
        (detail.reason for detail in envelope.error.details if detail.reason), ""
    )
    return reason, envelope.error.message


async def list_agent_registry_collection_per_project(
    project: dict[str, Any],
    collection: str,
    token: AgentRegistryToken,
    asset_type: str,
    query: CollectionQuery | None = None,
    host: str = AGENT_REGISTRY_HOST,
    rate_limiter: FixedWindowLimiter | None = None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Lists one collection, against whichever API `host` names.

    These collections are not in the asset inventory, so each is listed against its own
    API: Vertex agents on the Agent Platform, the rest on Agent Registry.

    A 403 is the common path through the fan-out rather than the edge case, and none of
    its reasons means the project is empty - they mean it cannot be read, so ending the
    generator does let the delete phase drop whatever that project contributed last run.
    It ends anyway, for the reason the probe exists: it tests these permissions per
    container before a resync starts, so the operator hears about a missing grant first.
    Raising stalls reconciliation for every kind in the config, which one ungranted
    project in a wide scope should not do. `search_all_resources_in_project` and the
    Pub/Sub listings make the same trade.
    """
    project_name = project["name"]
    url = build_url(host, project_name, collection)
    logger.info(f"Searching all {asset_type}'s in project {project_name}")
    try:
        async for items in paginated_agent_registry_query(
            url, collection, token, query, rate_limiter=rate_limiter
        ):
            for item in items:
                item[EXTRA_PROJECT_FIELD] = project
            yield items
    except httpx.HTTPStatusError as rejection:
        status = rejection.response.status_code
        reason, detail = _rejection_detail(rejection)
        api = urlparse(host).hostname
        if status == 403 and reason in ("SERVICE_DISABLED", "BILLING_DISABLED"):
            logger.warning(
                f"{api} returned {reason} for project {project_name}. Its "
                f"{asset_type}'s cannot be read, so any already in the catalogue are "
                f"deleted on this resync and stay gone until it is fixed. {detail}"
            )
        elif status == 403:
            logger.error(
                f"Service account doesn't have permissions to list {asset_type}'s from "
                f"project {project_name}. Reason: {reason or 'not given'}. {detail}"
            )
        elif status == 400:
            logger.error(
                f"{api} rejected the request for {asset_type}'s in project "
                f"{project_name}, which usually means the kind's filter. {detail}"
            )
            raise
        elif status == 404:
            logger.info(
                f"Couldn't list {asset_type}'s on project {project_name} since it's deleted"
            )
        else:
            raise
    else:
        logger.info(
            f"Successfully listed all {asset_type}'s within project {project_name}"
        )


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
