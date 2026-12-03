from typing import Any, AsyncGenerator, Type
from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.ec2.launch_template.actions import LaunchTemplateActionsMap
from aws.core.exporters.ec2.launch_template.models import (
    LaunchTemplate,
    PaginatedLaunchTemplateRequest,
    SingleLaunchTemplateRequest,
)
from aws.core.helpers.types import SupportedServices
from aws.core.helpers.utils import require_aws_resource
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector


class LaunchTemplateExporter(IResourceExporter[list[dict[str, Any]]]):
    _service_name: SupportedServices = "ec2"
    _model_cls: Type[LaunchTemplate] = LaunchTemplate
    _actions_map: Type[LaunchTemplateActionsMap] = LaunchTemplateActionsMap

    async def get_resource(
        self, options: SingleLaunchTemplateRequest
    ) -> dict[str, Any]:
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            response = await proxy.client.describe_launch_templates(  # type: ignore[attr-defined]
                LaunchTemplateIds=[options.launch_template_id]
            )
            templates = require_aws_resource(
                response.get("LaunchTemplates", []),
                error_code="InvalidLaunchTemplateId.NotFoundException",
                message=f"Launch template not found: {options.launch_template_id}",
                operation_name="DescribeLaunchTemplates",
            )
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            result = await inspector.inspect(
                templates,
                options.include,
                extra_context={
                    "AccountId": options.account_id,
                    "Region": options.region,
                },
            )
            return result[0] if result else {}

    async def get_paginated_resources(
        self, options: PaginatedLaunchTemplateRequest
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            paginator = proxy.get_paginator(
                "describe_launch_templates", "LaunchTemplates"
            )
            async for templates in paginator.paginate():
                if templates:
                    yield await inspector.inspect(
                        templates,
                        options.include,
                        extra_context={
                            "AccountId": options.account_id,
                            "Region": options.region,
                        },
                    )
                else:
                    yield []
