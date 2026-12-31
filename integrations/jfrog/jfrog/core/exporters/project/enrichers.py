import asyncio
from typing import Any

from loguru import logger
from port_ocean.core.ocean_types import RAW_ITEM
from port_ocean.utils.queue_utils import process_in_queue

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.core.exporters.abstract_enricher import AbstractEnricher
from jfrog.helpers.constants import MAX_CONCURRENT_REQUESTS
from jfrog.helpers.exceptions import JFrogPermissionError
from jfrog.helpers.utils import IgnoredError

PROJECT_GROUPS_ENDPOINT = "access/api/v1/projects/{project_key}/groups"
PROJECT_USERS_ENDPOINT = "access/api/v1/projects/{project_key}/users"


class MembersEnricher(AbstractEnricher[JFrogClient]):
    """Users and groups of each project with their roles, as ``__members``.
    JFrog has no bulk endpoint for this, so it costs two calls per project.
    A project whose members the token can't read gets an empty list."""

    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]:
        # process_in_queue returns results as they finish, so key them.
        members = dict(
            await process_in_queue(
                [item["project_key"] for item in items],
                self._members,
                concurrency=MAX_CONCURRENT_REQUESTS,
            )
        )
        return [{"members": members[item["project_key"]]} for item in items]

    async def _members(self, project_key: str) -> tuple[str, list[dict[str, Any]]]:
        return project_key, await self._project_members(project_key)

    async def _project_members(self, project_key: str) -> list[dict[str, Any]]:
        ignored = [IgnoredError(404, f"Project {project_key} no longer exists")]
        try:
            groups, users = await asyncio.gather(
                self.client.send_api_request(
                    PROJECT_GROUPS_ENDPOINT.format(project_key=project_key),
                    ignored_errors=ignored,
                ),
                self.client.send_api_request(
                    PROJECT_USERS_ENDPOINT.format(project_key=project_key),
                    ignored_errors=ignored,
                ),
            )
        except JFrogPermissionError as error:
            logger.warning(f"No access to members of project {project_key}: {error}")
            return []
        return [
            {**member, "type": member_type}
            for member_type, response in (("group", groups), ("user", users))
            for member in (response or {}).get("members", [])
        ]
