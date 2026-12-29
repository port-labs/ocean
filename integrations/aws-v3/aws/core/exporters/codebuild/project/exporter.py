from typing import Any
from collections.abc import AsyncGenerator
from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.codebuild.project.actions import CodeBuildProjectActionsMap
from aws.core.exporters.codebuild.project.models import CodeBuildProject
from aws.core.exporters.codebuild.project.models import (
    SingleCodeBuildProjectRequest,
    PaginatedCodeBuildProjectRequest,
)
from aws.core.helpers.types import SupportedServices
from aws.core.helpers.utils import require_aws_resource
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector


class CodeBuildProjectExporter(IResourceExporter[list[str]]):
    _service_name: SupportedServices = "codebuild"
    _model_cls: type[CodeBuildProject] = CodeBuildProject
    _actions_map: type[CodeBuildProjectActionsMap] = CodeBuildProjectActionsMap
    _pagination_batch_size: int = 100  # Limit defined by AWS's API

    async def get_resource(
        self, options: SingleCodeBuildProjectRequest
    ) -> dict[str, Any]:
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            # Live-event single-project fetch only has a project name from CloudTrail.
            # batch_get_projects omits missing projects instead of erroring. Confirm
            # it exists so the live-event handler can treat a stale update as delete.
            batch_response = await proxy.client.batch_get_projects(  # type: ignore[attr-defined]
                names=[options.project_name]
            )
            require_aws_resource(
                batch_response.get("projects"),
                error_code="ResourceNotFoundException",
                message=f"Project not found: {options.project_name}",
                operation_name="BatchGetProjects",
            )

            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            response = await inspector.inspect(
                [options.project_name],
                options.include,
                extra_context={
                    "AccountId": options.account_id,
                    "Region": options.region,
                },
            )
            return response[0] if response else {}

    async def get_paginated_resources(
        self, options: PaginatedCodeBuildProjectRequest
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            paginator = proxy.get_paginator("list_projects", "projects")

            async for projects in paginator.paginate(
                batch_size=self._pagination_batch_size
            ):
                if projects:
                    action_result = await inspector.inspect(
                        projects,
                        options.include,
                        extra_context={
                            "AccountId": options.account_id,
                            "Region": options.region,
                        },
                    )
                    yield action_result
                else:
                    yield []
