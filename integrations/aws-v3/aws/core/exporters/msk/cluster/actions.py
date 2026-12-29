from typing import Any

from aws.core.interfaces.action import Action, ActionMap


class ListClustersAction(Action[list[dict[str, Any]]]):
    """List MSK clusters as a pass-through action."""

    async def _execute(self, clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return MSK clusters as-is since list_clusters returns complete data."""
        return clusters


class MskClusterActionsMap(ActionMap[list[dict[str, Any]]]):
    """Groups all actions for MSK cluster resources."""

    defaults: list[type[Action[list[dict[str, Any]]]]] = [ListClustersAction]
    options: list[type[Action[list[dict[str, Any]]]]] = []
