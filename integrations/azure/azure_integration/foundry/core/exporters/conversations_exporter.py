from __future__ import annotations

from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from loguru import logger
from pydantic import ValidationError
from port_ocean.core.incremental.cursor_context import active_incremental_cursor
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.utils.async_iterators import throttle_batch_operation

from azure_integration.foundry.clients.http.foundry_client import FoundryApiError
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
from azure_integration.foundry.helpers.conversation_enrichment import (
    enrich_with_latest_response,
)
from azure_integration.foundry.models.responses import Response


class ConversationsExporter(
    EndpointScopedExporter[ListConversationsOptions, SingleConversationOptions]
):
    """Conversations via agent protocol and/or project openai/v1 list APIs."""

    resource = "conversations"
    strategy = CONVERSATION_INCREMENTAL

    async def get_paginated_resources(
        self, options: ListConversationsOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        index: dict[str, Response] | None = None
        if options.include_latest_response and active_incremental_cursor() is None:
            index = await self._index_latest_responses(options)

        async for page in super().get_paginated_resources(options):
            if options.include_latest_response:
                await self._attach_latest(page, options, index)
            yield page

    async def _index_latest_responses(
        self, options: ListConversationsOptions
    ) -> dict[str, Response]:
        listed = ListResponsesOptions(
            project_endpoint=options.project_endpoint,
            project_id=options.project_id,
            since_days=options.since_days,
            endpoint_scopes=list(options.endpoint_scopes),
        )
        responses: list[Response] = []
        async for page in ResponsesExporter(self.client).iter_response_pages(listed):
            for item in page:
                try:
                    responses.append(Response.model_validate(item))
                except ValidationError:
                    logger.warning(
                        "Skipping malformed Foundry response while indexing latest "
                        "{response_id}",
                        response_id=item.get("id") if isinstance(item, dict) else None,
                    )

        by_conversation: dict[str, list[Response]] = defaultdict(list)
        for response in responses:
            if conversation_id := response.resolved_conversation_id():
                by_conversation[conversation_id].append(response)

        return {
            conversation_id: max(
                group,
                key=lambda response: response.created_at_datetime()
                or datetime.min.replace(tzinfo=UTC),
            )
            for conversation_id, group in by_conversation.items()
        }

    async def _attach_latest(
        self,
        conversations: list[dict[str, Any]],
        options: ListConversationsOptions,
        index: dict[str, Response] | None,
    ) -> None:
        if not conversations:
            return
        if index is not None:
            for conversation in conversations:
                enrich_with_latest_response(
                    conversation, index.get(str(conversation.get("id") or ""))
                )
            return

        def bind(conversation: dict[str, Any]) -> Callable[[], Awaitable[None]]:
            async def run() -> None:
                await self._fetch_and_attach(conversation, options)

            return run

        await throttle_batch_operation(
            [bind(conversation) for conversation in conversations],
            concurrency=5,
        )

    async def _fetch_and_attach(
        self, conversation: dict[str, Any], options: ListConversationsOptions
    ) -> None:
        conversation_id = conversation.get("id")
        if not conversation_id:
            return
        agent_id = conversation.get("__foundryAgentId")
        try:
            latest = await ResponsesExporter(self.client).get_latest(
                ListResponsesOptions(
                    project_endpoint=options.project_endpoint,
                    project_id=options.project_id,
                    conversation_id=str(conversation_id),
                    agent_id=str(agent_id) if agent_id else None,
                    order="desc",
                    limit=1,
                )
            )
        except FoundryApiError as exc:
            logger.warning(
                "Could not fetch latest response for conversation {conversation_id}: {detail}",
                conversation_id=conversation_id,
                detail=exc,
            )
            return
        enrich_with_latest_response(conversation, latest)
