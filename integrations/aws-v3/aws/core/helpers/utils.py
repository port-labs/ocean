import json
from typing import Any, TypeVar, cast
from collections.abc import Callable, Awaitable
from aiobotocore.session import AioSession
from aws.auth.region_resolver import RegionResolver
from loguru import logger
import asyncio
from botocore.exceptions import ClientError

T = TypeVar("T")


def parse_json_object_dict(raw: Any) -> dict[str, Any]:
    """Parse JSON (or pass through a dict) into a ``dict[str, Any]``.

    Invalid, missing, or non-object payloads yield an empty dict so callers
    can tolerate per-item parse failures without failing a batch.
    """
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Failed to parse JSON object, using empty dict")
        return {}
    if not isinstance(parsed, dict):
        return {}
    return parsed


def require_aws_resource(
    items: list[T] | None,
    *,
    error_code: str,
    message: str,
    operation_name: str,
) -> list[T]:
    """Raise a not-found ClientError when a describe call returns no resources.

    Live-event handlers rely on this to distinguish a deleted resource from a
    successful empty inspect result when the AWS API returns an empty list.
    """
    if items:
        return items
    raise ClientError(
        {"Error": {"Code": error_code, "Message": message}},
        operation_name,
    )


def _general_service_exception_message_contains(
    exception: Exception, patterns: tuple[str, ...]
) -> bool:
    response = getattr(exception, "response", None)
    if not isinstance(response, dict):
        return False

    error = response.get("Error", {})
    if error.get("Code") != "GeneralServiceException":
        return False

    message = error.get("Message", "").lower()
    return any(pattern in message for pattern in patterns)


def is_access_denied_exception(e: Exception) -> bool:
    access_denied_error_codes = [
        "AccessDenied",
        "AccessDeniedException",
        "UnauthorizedOperation",
    ]
    response = getattr(e, "response", None)
    if isinstance(response, dict):
        error_code = response.get("Error", {}).get("Code")
        if error_code in access_denied_error_codes:
            return True
    return _general_service_exception_message_contains(
        e,
        (
            "access denied",
            "accessdenied",
            "unauthorized",
            "forbidden",
            "permission denied",
        ),
    )


def is_resource_not_found_exception(e: Exception) -> bool:
    resource_not_found_error_codes = [
        "ResourceNotFoundException",
        "ResourceNotFound",
        "ResourceNotFoundFault",
        "RepositoryPolicyNotFoundException",
        "LifecyclePolicyNotFoundException",
        "RepositoryNotFoundException",
        "ClusterNotFoundException",
        "ServiceNotFoundException",
        "TaskDefinitionNotFoundException",
        "NotFoundException",
        "NoSuchBucket",
        "DBInstanceNotFound",
        "DBClusterNotFoundFault",
        "CacheClusterNotFoundFault",
        "InvalidInstanceID.NotFound",
        "InvalidVolume.NotFound",
        "AWS.SimpleQueueService.NonExistentQueue",
        "PipelineNotFoundException",
        "PipelineExecutionNotFoundException",
        "DeploymentDoesNotExistException",
        "UserNotFoundFault",
        "404",
    ]
    response = getattr(e, "response", None)
    if isinstance(response, dict):
        error_code = response.get("Error", {}).get("Code")
        if error_code in resource_not_found_error_codes:
            return True
    return _general_service_exception_message_contains(
        e,
        (
            "not found",
            "notfound",
            "does not exist",
            "resourcenotfound",
        ),
    )


def is_cloud_control_type_unavailable_exception(e: Exception) -> bool:
    """Return True when Cloud Control cannot handle the requested type in this region.

    Covers types that are not registered, not available, or do not support the
    requested Cloud Control action (typically ListResources / GetResource).
    """
    unavailable_error_codes = [
        "TypeNotFoundException",
        "CFNRegistryException",
        "UnsupportedActionException",
        "ResourceNotExistsError",
    ]
    response = getattr(e, "response", None)
    if isinstance(response, dict):
        error_code = response.get("Error", {}).get("Code")
        if error_code in unavailable_error_codes:
            return True
        if error_code == "GeneralServiceException":
            error_message = response.get("Error", {}).get("Message", "").lower()
            return any(
                pattern in error_message
                for pattern in (
                    "type not found",
                    "is not registered",
                    "resource type is not available in this region",
                )
            )
    return False


def is_throttling_exception(e: Exception) -> bool:
    throttling_error_codes = [
        "ThrottlingException",
        "Throttling",
    ]
    response = getattr(e, "response", None)
    if isinstance(response, dict):
        error_code = response.get("Error", {}).get("Code")
        return error_code in throttling_error_codes
    return False


def is_recoverable_aws_exception(exception: Exception) -> bool:
    """
    Check if an AWS exception is recoverable and the action can continue.
    Recoverable exceptions (ResourceNotFound, AccessDenied, Throttling) allow processing to continue.
    Non-recoverable exceptions should be re-raised to break the action.

    Args:
        exception: The exception to check

    Returns:
        True if exception is recoverable and processing can continue, False if it should be re-raised
    """
    return (
        is_resource_not_found_exception(exception)
        or is_access_denied_exception(exception)
        or is_throttling_exception(exception)
    )


async def get_allowed_regions(session: AioSession, selector: Any) -> list[str]:
    resolver = RegionResolver(session, selector)
    return list(await resolver.get_allowed_regions())


async def execute_concurrent_aws_operations(
    input_items: list[Any],
    operation_func: Callable[[Any], Awaitable[Any]],
    get_resource_identifier: Callable[[Any], str],
    operation_name: str,
    concurrency_limit: int = 20,
) -> list[dict[str, Any]]:
    """
    Generic concurrent AWS operation executor with concurrency control.

    Args:
        input_items: List of input items (repositories, queues, instances, etc.)
        operation_func: Async function that takes an input item and returns result
        get_resource_identifier: Function to extract resource ID from input item
        operation_name: Name for logging (e.g., "repository policy")
        concurrency_limit: Maximum number of concurrent operations (default: 20)

    Returns:
        One entry per input item, in the same order as ``input_items``. An empty
        dict is returned for any item whose ``operation_func`` raised a
        recoverable AWS exception, so callers can rely on positional alignment
        when merging results with other concurrent operations.
    """
    semaphore = asyncio.BoundedSemaphore(concurrency_limit)

    async def bounded_operation(item: Any) -> Any:
        async with semaphore:
            return await operation_func(item)

    operation_results = await asyncio.gather(
        *(bounded_operation(item) for item in input_items),
        return_exceptions=True,
    )

    results: list[dict[str, Any]] = []
    success_count = 0
    for idx, result in enumerate(operation_results):
        if isinstance(result, Exception):
            resource_id = get_resource_identifier(input_items[idx])
            if is_recoverable_aws_exception(result):
                logger.warning(
                    f"Skipping {operation_name} for '{resource_id}': {result}"
                )
                results.append({})
                continue
            else:
                logger.error(
                    f"Error fetching {operation_name} for '{resource_id}': {result}"
                )
                raise result
        results.append(cast(dict[str, Any], result))
        success_count += 1

    logger.info(f"Successfully fetched {operation_name} for {success_count} resources")
    return results
