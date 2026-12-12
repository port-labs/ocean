from typing import Any, cast

from aws.core.interfaces.action import Action, ActionMap
from aws.core.helpers.utils import (
    is_access_denied_exception,
    is_resource_not_found_exception,
)
from loguru import logger

import asyncio


class ListAccountsAction(Action[list[dict[str, Any]]]):
    async def _execute(self, accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return account identifiers as-is, normalized for downstream actions."""
        return accounts


class ListParentsAction(Action[list[dict[str, Any]]]):
    async def _execute(self, accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        For each account, fetch all parent IDs using the Organizations paginator.
        Returns a list of dicts, each with a 'ParentIds' key.
        """
        results: list[dict[str, Any]] = []
        parent_results = await asyncio.gather(
            *(self._fetch_parents(acc) for acc in accounts),
            return_exceptions=True,
        )
        for idx, result in enumerate(parent_results):
            if isinstance(result, Exception):
                if is_access_denied_exception(result):
                    logger.warning(
                        f"Administrator or management account has been denied access to list parents for account {accounts[idx]['Id']}, {result}, skipping ..."
                    )
                    results.append({"Parents": []})
                    continue
                elif is_resource_not_found_exception(result):
                    logger.warning(
                        f"Failed to list parents for account {accounts[idx]['Id']}: {result}"
                    )
                    results.append({"Parents": []})
                    continue
                else:
                    raise result
            results.append(cast(dict[str, list[dict[str, Any]]], result))
        return results

    async def _fetch_parents(
        self, account: dict[str, Any]
    ) -> dict[str, list[dict[str, Any]]]:

        parents: list[dict[str, Any]] = []
        paginator = self.client.get_paginator("list_parents")
        async for page in paginator.paginate(ChildId=account["Id"]):
            parents.extend(page["Parents"])
        return {"Parents": parents}


class ListTagsForResourceAction(Action[list[dict[str, Any]]]):
    async def _execute(self, accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        tags_results = await asyncio.gather(
            *(self._fetch_tags(acc) for acc in accounts), return_exceptions=True
        )
        results: list[dict[str, Any]] = []
        for idx, result in enumerate(tags_results):
            if isinstance(result, Exception):
                if is_access_denied_exception(result):
                    logger.warning(
                        f"Administrator or management account has been denied access to list tags for account {accounts[idx]['Id']}, {result}, skipping ..."
                    )
                    results.append({})
                    continue
                elif is_resource_not_found_exception(result):
                    logger.warning(
                        f"Failed to list tags for account {accounts[idx]['Id']}: {result}"
                    )
                    results.append({})
                    continue
                else:
                    raise result

            results.append(cast(dict[str, Any], result))
        return results

    async def _fetch_tags(
        self, account: dict[str, Any]
    ) -> dict[str, list[dict[str, Any]]]:
        tags = []
        paginator = self.client.get_paginator("list_tags_for_resource")
        async for page in paginator.paginate(ResourceId=account["Id"]):
            tags.extend(page["Tags"])
        return {"Tags": tags}


class OrganizationsAccountActionsMap(ActionMap[list[dict[str, Any]]]):
    defaults: list[type[Action[list[dict[str, Any]]]]] = [
        ListAccountsAction,
    ]
    options: list[type[Action[list[dict[str, Any]]]]] = [
        ListParentsAction,
        ListTagsForResourceAction,
    ]
