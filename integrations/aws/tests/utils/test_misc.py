from utils.misc import (
    is_access_denied_exception,
    is_resource_not_found_exception,
    is_region_not_supported_exception,
    get_matching_kinds_and_blueprints_from_config,
    AsyncPaginator,
)
from typing import Any
from collections.abc import AsyncGenerator
import unittest
from utils.overrides import AWSResourceConfig, AWSDescribeResourcesSelector
from port_ocean.core.handlers.port_app_config.models import (
    PortResourceConfig,
    EntityMapping,
    MappingsConfig,
)
import pytest
from unittest.mock import MagicMock, AsyncMock


class MockException(Exception):
    def __init__(self, response: dict[str, Any] | None) -> None:
        self.response = response


def test_access_denied_exception_with_response() -> None:
    e = MockException(response={"Error": {"Code": "AccessDenied"}})
    assert is_access_denied_exception(e)


def test_access_denied_exception_without_response() -> None:
    e = MockException(response=None)
    assert not is_access_denied_exception(e)


def test_access_denied_exception_with_other_error() -> None:
    e = MockException(response={"Error": {"Code": "SomeOtherError"}})
    assert not is_access_denied_exception(e)


def test_access_denied_exception_no_response_attribute() -> None:
    e = Exception("Test exception")
    assert not is_access_denied_exception(e)


def test_resource_not_found_exception_with_response() -> None:
    e = MockException(response={"Error": {"Code": "ResourceNotFoundException"}})
    assert is_resource_not_found_exception(e)


def test_resource_not_found_exception_without_response() -> None:
    e = MockException(response=None)
    assert not is_resource_not_found_exception(e)


def test_resource_not_found_exception_with_other_error() -> None:
    e = MockException(response={"Error": {"Code": "SomeOtherError"}})
    assert not is_resource_not_found_exception(e)


def test_resource_not_found_exception_no_response_attribute() -> None:
    e = Exception("Test exception")
    assert not is_resource_not_found_exception(e)


def test_resource_not_found_general_service_exception_does_not_exist() -> None:
    """Test that 'does not exist' message wrapped in GeneralServiceException is detected"""
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "The requested resource does not exist",
            }
        }
    )
    assert is_resource_not_found_exception(e)


def test_access_denied_wrapped_in_general_service_exception() -> None:
    """Test that AccessDenied wrapped in GeneralServiceException is detected"""
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "Access Denied for this operation",
            }
        }
    )
    assert is_access_denied_exception(e)


def test_type_not_found_exception() -> None:
    e = MockException(response={"Error": {"Code": "TypeNotFoundException"}})
    assert is_region_not_supported_exception(e, "us-east-1")


def test_cfn_registry_exception() -> None:
    e = MockException(response={"Error": {"Code": "CFNRegistryException"}})
    assert is_region_not_supported_exception(e, "us-east-1")


def test_unsupported_action_exception() -> None:
    e = MockException(response={"Error": {"Code": "UnsupportedActionException"}})
    assert is_region_not_supported_exception(e, "us-east-1")


def test_resource_not_exists_error() -> None:
    e = MockException(response={"Error": {"Code": "ResourceNotExistsError"}})
    assert is_region_not_supported_exception(e, "us-east-1")


def test_type_not_available_with_other_error() -> None:
    e = MockException(response={"Error": {"Code": "InternalServiceError"}})
    assert not is_region_not_supported_exception(e, "us-east-1")


def test_type_not_available_no_response() -> None:
    e = Exception("plain error")
    assert not is_region_not_supported_exception(e, "us-east-1")


def test_type_not_available_general_service_exception() -> None:
    """GeneralServiceException with 'not available' message is detected."""
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "Resource type is not available in this region",
            }
        }
    )
    assert is_region_not_supported_exception(e, "us-east-1")


def test_type_not_available_general_service_exception_unsupported_unrelated() -> None:
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "The operation is unsupported due to a transient backend failure",
            }
        }
    )
    assert not is_region_not_supported_exception(e, "us-east-1")


def test_type_not_available_general_service_exception_not_available_unrelated() -> None:
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "Service not available, please try again later",
            }
        }
    )
    assert not is_region_not_supported_exception(e, "us-east-1")


def test_type_not_available_general_service_exception_is_not_registered() -> None:
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "Type AWS::Foo::Bar is not registered in the CloudFormation registry",
            }
        }
    )
    assert is_region_not_supported_exception(e, "us-east-1")


def test_type_not_available_general_service_exception_type_not_found() -> None:
    """GeneralServiceException with 'type not found' message is detected."""
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "Resource type not found in this region",
            }
        }
    )
    assert is_region_not_supported_exception(e, "us-east-1")


def test_region_not_enabled_invalid_client_token_id() -> None:
    e = MockException(response={"Error": {"Code": "InvalidClientTokenId"}})
    assert is_region_not_supported_exception(e, "af-south-1")


def test_region_not_enabled_auth_failure() -> None:
    e = MockException(response={"Error": {"Code": "AuthFailure"}})
    assert is_region_not_supported_exception(e, "ap-east-1")


def test_region_not_enabled_region_disabled() -> None:
    e = MockException(response={"Error": {"Code": "RegionDisabledException"}})
    assert is_region_not_supported_exception(e, "me-south-1")


def test_region_not_enabled_other_error() -> None:
    e = MockException(response={"Error": {"Code": "InternalServiceError"}})
    assert not is_region_not_supported_exception(e, "af-south-1")


def test_region_not_enabled_no_response() -> None:
    e = Exception("plain error")
    assert not is_region_not_supported_exception(e, "af-south-1")


def test_region_not_enabled_none_response() -> None:
    e = MockException(response=None)
    assert not is_region_not_supported_exception(e, "af-south-1")


def test_region_not_enabled_general_service_exception_opt_in_required() -> None:
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "opt-in required for this region",
            }
        }
    )
    assert is_region_not_supported_exception(e, "eu-south-1")


def test_region_not_enabled_non_opt_in_region_returns_false() -> None:
    """Non-opt-in regions should always return False regardless of error code."""
    e = MockException(response={"Error": {"Code": "InvalidClientTokenId"}})
    assert not is_region_not_supported_exception(e, "us-east-1")


def test_region_not_enabled_non_opt_in_region_general_service_exception() -> None:
    """Non-opt-in regions return False even with GeneralServiceException."""
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "opt-in required for this region",
            }
        }
    )
    assert not is_region_not_supported_exception(e, "us-west-2")


def test_region_not_enabled_general_service_exception_region_disabled() -> None:
    """GeneralServiceException with 'region has not been enabled' message is detected."""
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "The region has not been enabled",
            }
        }
    )
    assert is_region_not_supported_exception(e, "ap-southeast-3")


def test_region_not_enabled_general_service_exception_region_is_disabled() -> None:
    """GeneralServiceException with 'region is disabled' message is detected."""
    e = MockException(
        response={
            "Error": {
                "Code": "GeneralServiceException",
                "Message": "This region is disabled",
            }
        }
    )
    assert is_region_not_supported_exception(e, "il-central-1")


def test_region_not_enabled_unrecognized_client_exception() -> None:
    """UnrecognizedClientException in opt-in region is detected as region-not-supported."""
    e = MockException(response={"Error": {"Code": "UnrecognizedClientException"}})
    assert is_region_not_supported_exception(e, "ap-southeast-4")


def test_region_not_enabled_unrecognized_client_non_opt_in_region() -> None:
    """UnrecognizedClientException in non-opt-in region is NOT treated as region-not-supported."""
    e = MockException(response={"Error": {"Code": "UnrecognizedClientException"}})
    assert not is_region_not_supported_exception(e, "us-east-1")


class TestGetMatchingKindsAndBlueprintsFromConfig(unittest.TestCase):

    def test_get_matching_kinds_and_blueprints(self) -> None:
        # Set up actual object instances
        selector = AWSDescribeResourcesSelector(query="true")
        entity = EntityMapping(
            identifier="lambda_function",
            blueprint="LambdaBlueprint",
        )
        mapping = MappingsConfig(mappings=entity)
        port_resource_config = PortResourceConfig(entity=mapping)

        resource_config = AWSResourceConfig(
            kind="AWS::Lambda::Function", selector=selector, port=port_resource_config
        )

        kind = "AWS::Lambda::Function"
        region = "us-west-1"
        resource_config_list = [resource_config]

        allowed_kinds, disallowed_kinds = get_matching_kinds_and_blueprints_from_config(
            kind, region, resource_config_list
        )

        self.assertEqual(allowed_kinds, {kind: ["LambdaBlueprint"]})
        self.assertEqual(disallowed_kinds, {})

    def test_no_matching_kind(self) -> None:
        selector = AWSDescribeResourcesSelector(query="true")
        entity = EntityMapping(
            identifier="AnotherIdentifier",
            blueprint="DifferentBlueprint",
        )
        mapping = MappingsConfig(mappings=entity)
        port_resource_config = PortResourceConfig(entity=mapping)

        resource_config = AWSResourceConfig(
            kind="AWS::SomeOther::Resource",
            selector=selector,
            port=port_resource_config,
        )

        kind = "AWS::Lambda::Function"
        region = "us-west-1"
        resource_config_list = [resource_config]

        allowed_kinds, disallowed_kinds = get_matching_kinds_and_blueprints_from_config(
            kind, region, resource_config_list
        )

        self.assertEqual(allowed_kinds, {})
        self.assertEqual(disallowed_kinds, {})


@pytest.mark.asyncio
class TestAsyncPaginator:
    async def test_async_paginator(self, mock_session: AsyncMock) -> None:
        async with mock_session.client("cloudcontrol") as client:
            paginator = AsyncPaginator(client, "list_resources", "ResourceDescriptions")
            results = []

            async for items in paginator.paginate(TypeName="AWS::S3::Bucket"):
                results.extend(items)

            assert len(results) == 1
            assert results[0]["Identifier"] == "test-id"

    async def test_async_paginator_with_batch_size(
        self, mock_session: AsyncMock
    ) -> None:
        async with mock_session.client("cloudcontrol") as client:
            paginator = AsyncPaginator(client, "list_resources", "ResourceDescriptions")
            batches = []

            async for batch in paginator.paginate(
                batch_size=1, TypeName="AWS::S3::Bucket"
            ):
                batches.append(batch)

            assert len(batches) == 1
            assert len(batches[0]) == 1
            assert batches[0][0]["Identifier"] == "test-id"

    async def test_async_paginator_empty_response(
        self, mock_session: AsyncMock
    ) -> None:
        async with mock_session.client("cloudcontrol") as client:
            # Override the paginator for this specific test
            class EmptyPaginatorMock:
                async def paginate(
                    self, **kwargs: Any
                ) -> AsyncGenerator[dict[str, Any], None]:
                    yield {"ResourceDescriptions": []}

            client.get_paginator = MagicMock(return_value=EmptyPaginatorMock())

            paginator = AsyncPaginator(client, "list_resources", "ResourceDescriptions")
            results = []

            async for items in paginator.paginate(TypeName="AWS::S3::Bucket"):
                results.extend(items)

            assert len(results) == 0
