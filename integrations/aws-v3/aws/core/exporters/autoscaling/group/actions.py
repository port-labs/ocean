from typing import Any, Type

from aws.core.interfaces.action import Action, ActionMap


class DescribeAutoScalingGroupsAction(Action[list[dict[str, Any]]]):
    async def _execute(self, groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return groups


class AutoScalingGroupActionsMap(ActionMap[list[dict[str, Any]]]):
    defaults: list[Type[Action[list[dict[str, Any]]]]] = [
        DescribeAutoScalingGroupsAction
    ]
    options: list[Type[Action[list[dict[str, Any]]]]] = []
