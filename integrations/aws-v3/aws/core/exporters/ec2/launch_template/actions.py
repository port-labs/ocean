from typing import Any, Type
from aws.core.interfaces.action import Action, ActionMap


class DescribeLaunchTemplatesAction(Action[list[dict[str, Any]]]):
    async def _execute(self, templates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return templates


class LaunchTemplateActionsMap(ActionMap[list[dict[str, Any]]]):
    defaults: list[Type[Action[list[dict[str, Any]]]]] = [DescribeLaunchTemplatesAction]
    options: list[Type[Action[list[dict[str, Any]]]]] = []
