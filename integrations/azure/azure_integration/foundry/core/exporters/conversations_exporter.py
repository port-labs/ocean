from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from azure_integration.foundry.clients.http.foundry_client import (
    FoundryApiError,
    FoundryHttpClient,
)
from azure_integration.foundry.core.exporters.endpoint_scoped_exporter import (
    EndpointScopedExporter,
)
from azure_integration.foundry.core.options import (
    ListConversationsOptions,
    SingleConversationOptions,
)
from azure_integration.foundry.foundry_incremental import CONVERSATION_INCREMENTAL
from azure_integration.foundry.helpers.utils import normalize_foundry_item_timestamps


class ConversationsExporter(
    EndpointScopedExporter[ListConversationsOptions, SingleConversationOptions]
):
    """Conversations via agent protocol and/or project openai/v1 list APIs."""

    resource = "conversations"
    strategy = CONVERSATION_INCREMENTAL

    async def get_paginated_resources(
        self, options: ListConversationsOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for page in super().get_paginated_resources(options):
            if options.include_latest_response and page:
                await self._attach_latest_responses(options.project_endpoint, page)
            yield page

    async def _attach_latest_responses(
        self,
        project_endpoint: str,
        conversations: list[dict[str, Any]],
    ) -> None:
        """Attach ``__latestResponse`` from the newest listable response (one GET per conversation)."""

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
                normalize_foundry_item_timestamps(latest)
                conversation["__latestResponse"] = latest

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
