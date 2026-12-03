from typing import Any, AsyncGenerator, Type

from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.autoscaling.group.actions import AutoScalingGroupActionsMap
from aws.core.exporters.autoscaling.group.models import AutoScalingGroup, PaginatedAutoScalingGroupRequest, SingleAutoScalingGroupRequest
from aws.core.helpers.types import SupportedServices
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector


class AutoScalingGroupExporter(IResourceExporter[list[dict[str, Any]]]):
    _service_name: SupportedServices = "autoscaling"
    _model_cls: Type[AutoScalingGroup] = AutoScalingGroup
    _actions_map: Type[AutoScalingGroupActionsMap] = AutoScalingGroupActionsMap

    async def get_resource(self, options: SingleAutoScalingGroupRequest) -> dict[str, Any]:
        async with AioBaseClientProxy(self.session, options.region, self._service_name) as proxy:
            response = await proxy.client.describe_auto_scaling_groups(
                AutoScalingGroupNames=[options.auto_scaling_group_name]
            )
            inspector = ResourceInspector(proxy.client, self._actions_map(), lambda: self._model_cls())
            result = await inspector.inspect(response.get("AutoScalingGroups", []), options.include, extra_context={"AccountId": options.account_id, "Region": options.region})
            return result[0] if result else {}

    async def get_paginated_resources(self, options: PaginatedAutoScalingGroupRequest) -> AsyncGenerator[list[dict[str, Any]], None]:
        async with AioBaseClientProxy(self.session, options.region, self._service_name) as proxy:
            inspector = ResourceInspector(proxy.client, self._actions_map(), lambda: self._model_cls())
            paginator = proxy.get_paginator("describe_auto_scaling_groups", "AutoScalingGroups")
            async for groups in paginator.paginate():
                yield await inspector.inspect(groups, options.include, extra_context={"AccountId": options.account_id, "Region": options.region})
