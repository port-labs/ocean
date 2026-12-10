from typing import Any, Type

from loguru import logger

from aws.core.helpers.utils import is_recoverable_aws_exception
from aws.core.interfaces.action import Action, ActionMap


class DescribeLoadBalancersAction(Action[list[dict[str, Any]]]):
    async def _execute(
        self, load_balancers: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        return load_balancers


class DescribeTagsAction(Action[list[dict[str, Any]]]):
    """Fetch ELBv2 tags while preserving one result per load balancer."""

    async def _execute(
        self, load_balancers: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        if not load_balancers:
            return []

        results: dict[str, list[dict[str, Any]]] = {}
        arns = [resource["LoadBalancerArn"] for resource in load_balancers]
        for start in range(0, len(arns), 20):
            batch = arns[start : start + 20]
            try:
                response = await self.client.describe_tags(ResourceArns=batch)
            except Exception as exc:
                if not is_recoverable_aws_exception(exc):
                    raise
                logger.warning("Unable to fetch ELBv2 tags: {}", exc)
                continue

            for description in response.get("TagDescriptions", []):
                arn = description.get("ResourceArn")
                if isinstance(arn, str):
                    results[arn] = description.get("Tags", [])

        return [{"Tags": results.get(arn, [])} for arn in arns]


class ElasticLoadBalancingV2ActionsMap(ActionMap[list[dict[str, Any]]]):
    defaults: list[Type[Action[list[dict[str, Any]]]]] = [
        DescribeLoadBalancersAction,
        DescribeTagsAction,
    ]
    options: list[Type[Action[list[dict[str, Any]]]]] = []
