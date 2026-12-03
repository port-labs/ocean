from typing import Any, Type
from aws.core.interfaces.action import Action, ActionMap

class DescribeLoadBalancersAction(Action[list[dict[str, Any]]]):
    async def _execute(self, load_balancers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return load_balancers

class ElasticLoadBalancingV2ActionsMap(ActionMap[list[dict[str, Any]]]):
    defaults: list[Type[Action[list[dict[str, Any]]]]] = [DescribeLoadBalancersAction]
    options: list[Type[Action[list[dict[str, Any]]]]] = []
