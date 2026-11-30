from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger
from port_ocean.core.incremental.cursor_context import active_incremental_cursor
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from azure_integration.foundry.clients.http.foundry_client import (
    FoundryApiError,
    FoundryHttpClient,
)
from azure_integration.foundry.core.exporters.endpoint_scoped_exporter import (
    EndpointScopedExporter,
)
from azure_integration.foundry.core.exporters.responses_exporter import (
    ResponsesExporter,
)
from azure_integration.foundry.core.options import (
    ListConversationsOptions,
    ListResponsesOptions,
    SingleConversationOptions,
)
from azure_integration.foundry.foundry_incremental import CONVERSATION_INCREMENTAL
from azure_integration.foundry.helpers.latest_response import (
    index_latest_response,
    latest_response_snapshot,
)


class ConversationsExporter(
    EndpointScopedExporter[ListConversationsOptions, SingleConversationOptions]
):
    """Conversations via agent protocol and/or project openai/v1 list APIs."""

    resource = "conversations"
    strategy = CONVERSATION_INCREMENTAL

    async def get_paginated_resources(
        self, options: ListConversationsOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        latest_index: dict[str, dict[str, Any]] | None = None
        if options.include_latest_response and active_incremental_cursor() is None:
            latest_index = await self._build_latest_response_index(options)

        async for page in super().get_paginated_resources(options):
            if options.include_latest_response and page:
                if latest_index is not None:
                    self._attach_latest_from_index(page, latest_index)
                else:
                    await self._attach_latest_responses_per_conversation(
                        options.project_endpoint, page
                    )
            yield page

    async def _build_latest_response_index(
        self, options: ListConversationsOptions
    ) -> dict[str, dict[str, Any]]:
        response_options = ListResponsesOptions(
            project_endpoint=options.project_endpoint,
            project_id=options.project_id,
            since_days=options.since_days,
            endpoint_scopes=list(options.endpoint_scopes),
        )
        index: dict[str, dict[str, Any]] = {}
        exporter = ResponsesExporter(self.client)
        async for page in exporter.iter_response_pages(response_options):
            for item in page:
                index_latest_response(index, item)
        return index

    @staticmethod
    def _attach_latest_from_index(
        conversations: list[dict[str, Any]],
        index: dict[str, dict[str, Any]],
    ) -> None:
        for conversation in conversations:
            conversation_id = conversation.get("id")
            if not conversation_id:
                continue
            latest = index.get(str(conversation_id))
            if latest is not None:
                conversation["__latestResponse"] = latest_response_snapshot(latest)

    async def _attach_latest_responses_per_conversation(
        self,
        project_endpoint: str,
        conversations: list[dict[str, Any]],
    ) -> None:
        """Incremental sync: one filtered list GET per conversation."""

        async def attach(conversation: dict[str, Any]) -> None:
            conversation_id = conversation.get("id")
            if not conversation_id:
                return
            try:
                latest = await self._fetch_latest_response(
                    project_endpoint, str(conversation_id)
                )
            except FoundryApiError as exc:
                logger.warning(
                    "Could not fetch latest response for conversation {conversation_id}: {detail}",
                    conversation_id=conversation_id,
                    detail=exc,
                )
                return
            if latest:
                conversation["__latestResponse"] = latest_response_snapshot(latest)

        await asyncio.gather(*(attach(conversation) for conversation in conversations))

    async def _fetch_latest_response(
        self, project_endpoint: str, conversation_id: str
    ) -> dict[str, Any] | None:
        url = self.client.build_url(project_endpoint, "openai/v1/responses")
        payload = await self.client.send_api_request(
            url,
            params={
                "conversation_id": conversation_id,
                "order": "desc",
                "limit": 1,
            },
        )
        items = FoundryHttpClient.items_from_payload(payload)
        if not items:
            return None
        return items[0]
