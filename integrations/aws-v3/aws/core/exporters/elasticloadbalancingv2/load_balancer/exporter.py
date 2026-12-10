from typing import Any, AsyncGenerator, Type

from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.elasticloadbalancingv2.load_balancer.actions import (
    ElasticLoadBalancingV2ActionsMap,
)
from aws.core.exporters.elasticloadbalancingv2.load_balancer.models import (
    LoadBalancer,
    PaginatedLoadBalancerRequest,
    SingleLoadBalancerRequest,
)
from aws.core.helpers.types import SupportedServices
from aws.core.helpers.utils import require_aws_resource
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector


class ElasticLoadBalancingV2Exporter(IResourceExporter[list[dict[str, Any]]]):
    _service_name: SupportedServices = "elbv2"
    _model_cls: Type[LoadBalancer] = LoadBalancer
    _actions_map: Type[ElasticLoadBalancingV2ActionsMap] = (
        ElasticLoadBalancingV2ActionsMap
    )

    async def get_resource(self, options: SingleLoadBalancerRequest) -> dict[str, Any]:
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            response = await proxy.client.describe_load_balancers(  # type: ignore[attr-defined]
                LoadBalancerArns=[options.load_balancer_arn]
            )
            resources = require_aws_resource(
                response.get("LoadBalancers", []),
                error_code="LoadBalancerNotFound",
                message=f"Load balancer not found: {options.load_balancer_arn}",
                operation_name="DescribeLoadBalancers",
            )
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            result = await inspector.inspect(
                resources,
                options.include,
                extra_context={
                    "AccountId": options.account_id,
                    "Region": options.region,
                },
            )
            return result[0] if result else {}

    async def get_paginated_resources(
        self, options: PaginatedLoadBalancerRequest
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            paginator = proxy.get_paginator("describe_load_balancers", "LoadBalancers")
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            async for resources in paginator.paginate():
                if resources:
                    yield await inspector.inspect(
                        resources,
                        options.include,
                        extra_context={
                            "AccountId": options.account_id,
                            "Region": options.region,
                        },
                    )
                else:
                    yield []
