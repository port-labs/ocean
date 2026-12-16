from dataclasses import dataclass
from typing import Any, cast
from aws.core.interfaces.action import Action, ActionMap, BaseActionInput
from loguru import logger
import asyncio

from aws.utils import RegionHelper


@dataclass
class DeploymentGroupActionInput(BaseActionInput[str]):
    app_name: str
    account_id: str
    region: str


class GetDeploymentGroupDetailsAction(Action[DeploymentGroupActionInput]):
    """Fetches detailed information for CodeDeploy deployment groups."""

    async def _execute(
        self, groups_data: DeploymentGroupActionInput
    ) -> list[dict[str, Any]]:
        results = (
            await self.client.batch_get_deployment_groups(
                applicationName=groups_data.app_name,
                deploymentGroupNames=groups_data.items,
            )
        ).get("deploymentGroupsInfo", [])
        logger.info(
            f"Successfully fetched details for {len(results)} CodeDeploy deployment groups"
        )
        return results


class GetDeploymentGroupTags(Action[DeploymentGroupActionInput]):
    async def _execute(
        self, groups_data: DeploymentGroupActionInput
    ) -> list[dict[str, Any]]:
        tags = await asyncio.gather(
            *(
                self._fetch_tags(
                    app_name=groups_data.app_name,
                    group_name=group,
                    region=groups_data.region,
                    account_id=groups_data.account_id,
                )
                for group in groups_data.items
            ),
            return_exceptions=True,
        )

        results: list[dict[str, Any]] = []
        for idx, tag_result in enumerate(tags):
            if isinstance(tag_result, Exception):
                logger.error(
                    f"Error fetching tags for DeploymentGroup '{groups_data.app_name}/{groups_data.items[idx]}': {tag_result}"
                )
                results.append({})
                continue
            results.append(cast(dict[str, Any], tag_result))
        return results

    async def _fetch_tags(
        self, app_name: str, group_name: str, region: str, account_id: str
    ) -> list[dict[str, Any]]:
        arn = f"arn:{RegionHelper.get_partition()}:codedeploy:{region}:{account_id}:deploymentgroup:{app_name}/{group_name}"
        return await self.client.list_tags_for_resource(ResourceArn=arn)


class CodeDeployDeploymentGroupActionsMap(ActionMap[DeploymentGroupActionInput]):
    """Groups all actions for CodeDeploy deployment groups."""

    defaults: list[type[Action[DeploymentGroupActionInput]]] = [
        GetDeploymentGroupDetailsAction,
    ]
    options: list[type[Action[DeploymentGroupActionInput]]] = [
        GetDeploymentGroupTags,
    ]
