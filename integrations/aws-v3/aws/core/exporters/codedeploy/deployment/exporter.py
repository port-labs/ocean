from typing import Any
from collections.abc import AsyncGenerator
from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.codedeploy.deployment.actions import (
    CodeDeployDeploymentActionsMap,
)
from aws.core.exporters.codedeploy.deployment.models import CodeDeployDeployment
from aws.core.exporters.codedeploy.deployment.models import (
    SingleCodeDeployDeploymentRequest,
    PaginatedCodeDeployDeploymentRequest,
)
from aws.core.helpers.types import SupportedServices
from aws.core.helpers.utils import require_aws_resource
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector


class CodeDeployDeploymentExporter(IResourceExporter[list[str]]):
    _service_name: SupportedServices = "codedeploy"
    _model_cls: type[CodeDeployDeployment] = CodeDeployDeployment
    _actions_map: type[CodeDeployDeploymentActionsMap] = CodeDeployDeploymentActionsMap

    async def get_resource(
        self, options: SingleCodeDeployDeploymentRequest
    ) -> dict[str, Any]:
        """Fetch detailed attributes of a single CodeDeploy deployment."""
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            # Live-event single-deployment fetch only has a deployment id from CloudTrail.
            # The inspector actions swallow get_deployment failures and still emit a
            # deploymentId stub. Confirm the deployment exists before inspecting.
            deployment_response = await proxy.client.get_deployment(  # type: ignore[attr-defined]
                deploymentId=options.deployment_id
            )
            deployment_info = deployment_response.get("deploymentInfo")
            require_aws_resource(
                [deployment_info] if deployment_info else [],
                error_code="DeploymentDoesNotExistException",
                message=f"Deployment not found: {options.deployment_id}",
                operation_name="GetDeployment",
            )

            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            response = await inspector.inspect(
                [options.deployment_id],
                options.include,
                extra_context={
                    "AccountId": options.account_id,
                    "Region": options.region,
                },
            )
            return response[0] if response else {}

    async def get_paginated_resources(
        self, options: PaginatedCodeDeployDeploymentRequest
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Fetch all CodeDeploy deployments in a region."""
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )

            paginator = proxy.get_paginator("list_deployments", "deployments")

            async for deployment_ids in paginator.paginate():
                if deployment_ids:
                    action_result = await inspector.inspect(
                        deployment_ids,
                        options.include,
                        extra_context={
                            "AccountId": options.account_id,
                            "Region": options.region,
                        },
                    )
                    yield action_result
                else:
                    yield []
