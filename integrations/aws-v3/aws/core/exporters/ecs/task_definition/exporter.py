from typing import Any
from collections.abc import AsyncGenerator

from botocore.exceptions import ClientError

from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.ecs.task_definition.actions import EcsTaskDefinitionActionsMap
from aws.core.exporters.ecs.task_definition.models import TaskDefinition
from aws.core.exporters.ecs.task_definition.models import (
    SingleTaskDefinitionRequest,
    PaginatedTaskDefinitionRequest,
)
from aws.core.helpers.types import SupportedServices
from aws.core.helpers.utils import require_aws_resource
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector


class EcsTaskDefinitionExporter(IResourceExporter[list[str]]):
    _service_name: SupportedServices = "ecs"
    _model_cls: type[TaskDefinition] = TaskDefinition
    _actions_map: type[EcsTaskDefinitionActionsMap] = EcsTaskDefinitionActionsMap

    async def get_resource(
        self, options: SingleTaskDefinitionRequest
    ) -> dict[str, Any]:
        """Fetch detailed attributes of a single ECS task definition."""

        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            try:
                describe_response = await proxy.client.describe_task_definition(  # type: ignore[attr-defined]
                    taskDefinition=options.task_definition_arn,
                )
            except ClientError as error:
                if (
                    error.response.get("Error", {}).get("Code") == "ClientException"
                    and "unable to describe task definition"
                    in error.response.get("Error", {}).get("Message", "").lower()
                ):
                    raise ClientError(
                        {
                            "Error": {
                                "Code": "TaskDefinitionNotFoundException",
                                "Message": (
                                    "Task definition not found: "
                                    f"{options.task_definition_arn}"
                                ),
                            }
                        },
                        "DescribeTaskDefinition",
                    ) from error
                raise

            require_aws_resource(
                [describe_response.get("taskDefinition")],
                error_code="TaskDefinitionNotFoundException",
                message=(f"Task definition not found: {options.task_definition_arn}"),
                operation_name="DescribeTaskDefinition",
            )

            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            response = await inspector.inspect(
                [options.task_definition_arn],
                options.include,
                extra_context={
                    "AccountId": options.account_id,
                    "Region": options.region,
                },
            )

            return response[0] if response else {}

    async def get_paginated_resources(
        self, options: PaginatedTaskDefinitionRequest
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Fetch all active ECS task definitions in the region."""

        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            paginator = proxy.get_paginator(
                "list_task_definitions", "taskDefinitionArns"
            )

            async for task_definition_arns in paginator.paginate(status="ACTIVE"):
                if task_definition_arns:
                    action_result = await inspector.inspect(
                        task_definition_arns,
                        options.include,
                        extra_context={
                            "AccountId": options.account_id,
                            "Region": options.region,
                        },
                    )
                    yield action_result
