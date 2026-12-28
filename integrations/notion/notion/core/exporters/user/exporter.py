from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from notion.clients.http.notion_client import NotionClient
from notion.core.exporters.abstract_exporter import AbstractExporter

from .options import ListUserOptions, SingleUserOptions

USERS_ENDPOINT = "users"
USER_ENDPOINT = "users/{user_id}"
CAPABILITY = "Read user information"


class UserExporter(AbstractExporter[NotionClient]):
    """Workspace members and bots. Guests aren't returned by Notion."""

    async def _get_resource(self, options: SingleUserOptions) -> RAW_ITEM:
        return await self.client.send_api_request(
            USER_ENDPOINT.format(user_id=options.user_id), capability=CAPABILITY
        )

    async def _get_resources(
        self, options: ListUserOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for users in self.client.send_paginated_request(
            USERS_ENDPOINT, capability=CAPABILITY
        ):
            yield users
