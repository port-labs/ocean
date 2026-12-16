from typing import Any

from aws.core.interfaces.action import Action, ActionMap


class DescribeClustersAction(Action[list[str]]):
    async def _execute(self, cluster_arns: list[str]) -> list[dict[str, Any]]:
        if not cluster_arns:
            return []

        response = await self.client.describe_clusters(
            clusters=cluster_arns,
            include=["TAGS", "ATTACHMENTS", "SETTINGS", "CONFIGURATIONS", "STATISTICS"],
        )

        clusters = response["clusters"]
        return clusters


class EcsClusterActionsMap(ActionMap[list[str]]):
    defaults: list[type[Action[list[str]]]] = [
        DescribeClustersAction,
    ]
    options: list[type[Action[list[str]]]] = []
