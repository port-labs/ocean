from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from notion.clients.http.notion_client import NotionClient
from notion.clients.models import NotionObject
from notion.core.exporters.abstract_exporter import AbstractExporter
from notion.core.exporters.data_source import (
    DataSourceExporter,
    ListDataSourceOptions,
)

from .options import ListDatabaseOptions, SingleDatabaseOptions

DATABASE_ENDPOINT = "databases/{database_id}"
CAPABILITY = "Read content"


class DatabaseExporter(AbstractExporter[NotionClient]):
    """Database containers, with the ids and names of their data sources.

    Search can't return databases since Notion-Version 2025-09-03, only data
    sources, so databases are found through their data sources' parent and then
    retrieved, one call per database.
    """

    async def get_resource(self, options: SingleDatabaseOptions) -> RAW_ITEM:
        return await self.client.send_api_request(
            DATABASE_ENDPOINT.format(database_id=options.database_id),
            capability=CAPABILITY,
        )

    async def get_resources(
        self, options: ListDatabaseOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        seen: set[str] = set()
        data_sources = DataSourceExporter(self.client)
        async for batch in data_sources.get_resources(ListDataSourceOptions()):
            databases = []
            for data_source in batch:
                database_id = NotionObject.of(data_source).parent.database_id
                if not database_id or database_id in seen:
                    continue
                seen.add(database_id)
                database = await self.get_resource(
                    SingleDatabaseOptions(database_id=database_id)
                )
                if database and NotionObject.of(database).is_live("database"):
                    databases.append(database)
            if databases:
                yield databases
