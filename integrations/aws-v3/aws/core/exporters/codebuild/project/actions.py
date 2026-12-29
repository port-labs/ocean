from typing import Any
from aws.core.interfaces.action import Action, ActionMap
from loguru import logger


class GetProjectDetailsAction(Action[list[str]]):
    """Fetches detailed information about CodeBuild projects."""

    async def _execute(self, resources: list[str]) -> list[dict[str, Any]]:
        response = await self.client.batch_get_projects(names=resources)
        projects = response.get("projects", [])
        logger.info(f"Fetched details for {len(projects)} projects")

        return projects


class CodeBuildProjectActionsMap(ActionMap[list[str]]):
    """Groups all actions for CodeBuild project resource type."""

    defaults: list[type[Action[list[str]]]] = [
        GetProjectDetailsAction,
    ]
    options: list[type[Action[list[str]]]] = []
