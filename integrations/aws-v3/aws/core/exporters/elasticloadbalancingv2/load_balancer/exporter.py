from typing import Any, AsyncGenerator, Type
from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.elasticloadbalancingv2.load_balancer.actions import ElasticLoadBalancingV2ActionsMap
from aws.core.exporters.elasticloadbalancingv2.load_balancer.models import LoadBalancer, PaginatedLoadBalancerRequest, SingleLoadBalancerRequest
from aws.core.helpers.types import SupportedServices
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector

class ElasticLoadBalancingV2Exporter(IResourceExporter[list[dict[str, Any]]]):
    _service_name: SupportedServices = "elasticloadbalancing"
    _model_cls: Type[LoadBalancer] = LoadBalancer

    async def _inspect(self, proxy: Any, resources: list[dict[str, Any]], options: Any) -> list[dict[str, Any]]:
        for resource in resources:
            response = await proxy.client.describe_tags(ResourceArns=[resource["LoadBalancerArn"]])
            resource["Tags"] = response.get("TagDescriptions", [{}])[0].get("Tags", [])
        inspector = ResourceInspector(proxy.client, ElasticLoadBalancingV2ActionsMap(), lambda: self._model_cls())
        return await inspector.inspect(resources, options.include, extra_context={"AccountId": options.account_id, "Region": options.region})

    async def get_resource(self, options: SingleLoadBalancerRequest) -> dict[str, Any]:
        async with AioBaseClientProxy(self.session, options.region, self._service_name) as proxy:
            response = await proxy.client.describe_load_balancers(LoadBalancerArns=[options.load_balancer_arn])
            result = await self._inspect(proxy, response.get("LoadBalancers", []), options)
            return result[0] if result else {}

    async def get_paginated_resources(self, options: PaginatedLoadBalancerRequest) -> AsyncGenerator[list[dict[str, Any]], None]:
        async with AioBaseClientProxy(self.session, options.region, self._service_name) as proxy:
            paginator = proxy.get_paginator("describe_load_balancers", "LoadBalancers")
            async for resources in paginator.paginate():
                yield await self._inspect(proxy, resources, options) if resources else []
