import pytest
from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch
from botocore.exceptions import ClientError
from aws.core.exporters.ecs.service.exporter import EcsServiceExporter
from aws.core.exporters.ecs.service.models import (
    SingleServiceRequest,
    PaginatedServiceRequest,
)


class TestEcsServiceExporter:

    @pytest.fixture
    def mock_session(self) -> AsyncMock:
        """Create a mock AioSession for testing."""
        return AsyncMock()

    @pytest.fixture
    def exporter(self, mock_session: AsyncMock) -> EcsServiceExporter:
        """Create an EcsServiceExporter instance for testing."""
        return EcsServiceExporter(mock_session)

    def test_service_name(self, exporter: EcsServiceExporter) -> None:
        """Test that the service name is correctly set."""
        assert exporter._service_name == "ecs"

    def test_initialization(self, mock_session: AsyncMock) -> None:
        """Test that the exporter initializes correctly."""
        exporter = EcsServiceExporter(mock_session)
        assert exporter.session == mock_session
        assert exporter._service_name == "ecs"

    @pytest.mark.asyncio
    async def test_get_resource_single_service(
        self, exporter: EcsServiceExporter
    ) -> None:
        """Test fetching a single ECS service."""
        options = SingleServiceRequest(
            service_name="test-service",
            cluster_name="test-cluster",
            region="us-east-1",
            account_id="123456789012",
        )

        mock_service_data = {
            "serviceName": "test-service",
            "serviceArn": "arn:aws:ecs:us-east-1:123456789012:service/test-cluster/test-service",
            "clusterArn": "arn:aws:ecs:us-east-1:123456789012:cluster/test-cluster",
            "status": "ACTIVE",
            "desiredCount": 2,
            "runningCount": 2,
        }

        with patch(
            "aws.core.exporters.ecs.service.exporter.AioBaseClientProxy"
        ) as mock_proxy_class:
            mock_proxy = AsyncMock()
            mock_client = AsyncMock()
            mock_proxy.client = mock_client
            mock_proxy_class.return_value.__aenter__.return_value = mock_proxy
            mock_client.describe_services.return_value = {
                "services": [mock_service_data]
            }

            mock_inspector = AsyncMock()
            mock_inspector.inspect.return_value = [mock_service_data]

            with patch(
                "aws.core.exporters.ecs.service.exporter.ResourceInspector",
                return_value=mock_inspector,
            ):
                result = await exporter.get_resource(options)

        assert result == mock_service_data
        mock_client.describe_services.assert_awaited_once_with(
            cluster="arn:aws:ecs:us-east-1:123456789012:cluster/test-cluster",
            services=[
                "arn:aws:ecs:us-east-1:123456789012:service/test-cluster/test-service"
            ],
            include=["TAGS"],
        )
        mock_inspector.inspect.assert_called_once()

        # Verify the service ARN was passed correctly
        call_args = mock_inspector.inspect.call_args[0][0]
        assert len(call_args) == 1
        assert (
            call_args[0]
            == "arn:aws:ecs:us-east-1:123456789012:service/test-cluster/test-service"
        )

        # Verify extra_context was passed correctly
        extra_context = mock_inspector.inspect.call_args[1]["extra_context"]
        assert extra_context["AccountId"] == "123456789012"
        assert extra_context["Region"] == "us-east-1"
        assert (
            extra_context["ClusterArn"]
            == "arn:aws:ecs:us-east-1:123456789012:cluster/test-cluster"
        )

    @pytest.mark.asyncio
    async def test_get_resource_describe_services_not_found(
        self, exporter: EcsServiceExporter
    ) -> None:
        """Missing services must raise before stub resources are built."""
        options = SingleServiceRequest(
            service_name="nonexistent-service",
            cluster_name="test-cluster",
            region="us-east-1",
            account_id="123456789012",
        )

        with patch(
            "aws.core.exporters.ecs.service.exporter.AioBaseClientProxy"
        ) as mock_proxy_class:
            mock_proxy = AsyncMock()
            mock_client = AsyncMock()
            mock_proxy.client = mock_client
            mock_proxy_class.return_value.__aenter__.return_value = mock_proxy
            mock_client.describe_services.return_value = {"services": []}

            with patch(
                "aws.core.exporters.ecs.service.exporter.ResourceInspector"
            ) as mock_inspector_class:
                with pytest.raises(ClientError) as exc_info:
                    await exporter.get_resource(options)

        assert exc_info.value.response["Error"]["Code"] == "ServiceNotFoundException"
        mock_inspector_class.assert_not_called()

    @pytest.mark.asyncio
    @patch("aws.core.exporters.ecs.service.exporter.AioBaseClientProxy")
    @patch("aws.core.exporters.ecs.service.exporter.ResourceInspector")
    async def test_get_paginated_resources_success(
        self,
        mock_inspector_class: MagicMock,
        mock_proxy_class: MagicMock,
        exporter: EcsServiceExporter,
    ) -> None:
        """Test successful paginated resource fetching."""
        mock_proxy = AsyncMock()
        mock_proxy_class.return_value.__aenter__.return_value = mock_proxy

        # Mock cluster paginator
        async def mock_cluster_paginate() -> AsyncGenerator[list[str], None]:
            yield ["arn:aws:ecs:us-east-1:123456789012:cluster/cluster1"]

        # Mock service paginator
        async def mock_service_paginate() -> AsyncGenerator[list[str], None]:
            yield [
                "arn:aws:ecs:us-east-1:123456789012:service/cluster1/service1",
                "arn:aws:ecs:us-east-1:123456789012:service/cluster1/service2",
            ]

        class MockClusterPaginator:
            def paginate(self) -> AsyncGenerator[list[str], None]:
                return mock_cluster_paginate()

        class MockServicePaginator:
            def paginate(
                self, cluster: Any = None, batch_size: Any = None
            ) -> AsyncGenerator[list[str], None]:
                return mock_service_paginate()

        def mock_get_paginator(operation: str, result_key: str) -> Any:
            if operation == "list_clusters":
                return MockClusterPaginator()
            elif operation == "list_services":
                return MockServicePaginator()
            return None

        mock_proxy.get_paginator = MagicMock(side_effect=mock_get_paginator)

        mock_inspector = AsyncMock()
        mock_inspector_class.return_value = mock_inspector

        mock_service_details = [
            {
                "serviceName": "service1",
                "serviceArn": "arn:aws:ecs:us-east-1:123456789012:service/cluster1/service1",
                "clusterArn": "arn:aws:ecs:us-east-1:123456789012:cluster/cluster1",
                "status": "ACTIVE",
            },
            {
                "serviceName": "service2",
                "serviceArn": "arn:aws:ecs:us-east-1:123456789012:service/cluster1/service2",
                "clusterArn": "arn:aws:ecs:us-east-1:123456789012:cluster/cluster1",
                "status": "ACTIVE",
            },
        ]

        mock_inspector.inspect.return_value = mock_service_details

        # Execute
        options = PaginatedServiceRequest(
            region="us-east-1",
            account_id="123456789012",
        )

        results = []
        async for result in exporter.get_paginated_resources(options):
            results.extend(result)

        # Verify
        assert len(results) == 2
        assert results[0]["serviceName"] == "service1"
        assert results[1]["serviceName"] == "service2"

        # Verify service ARNs were passed correctly
        call_args = mock_inspector.inspect.call_args[0][0]
        assert len(call_args) == 2
        assert (
            call_args[0]
            == "arn:aws:ecs:us-east-1:123456789012:service/cluster1/service1"
        )
        assert (
            call_args[1]
            == "arn:aws:ecs:us-east-1:123456789012:service/cluster1/service2"
        )
