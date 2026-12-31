from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger
from pydantic import ValidationError
from port_ocean.context.ocean import ocean
from port_ocean.core.models import (
    IntegrationRun,
    WorkflowNodeRun,
)

from azure_integration.foundry.clients.http.foundry_client import FoundryHttpClient
from azure_integration.foundry.helpers.foundry_client_for_run import (
    foundry_client_for_run,
)
from azure_integration.foundry.core.exporters.conversations_exporter import (
    ConversationsExporter,
)
from azure_integration.foundry.core.exporters.responses_exporter import (
    ResponsesExporter,
)
from azure_integration.foundry.core.options import (
    EndpointScope,
    SingleConversationOptions,
    SingleResponseOptions,
)
from azure_integration.foundry.actions.utils import invoke_scope_from_run
from azure_integration.foundry.helpers.conversation_enrichment import (
    enrich_with_latest_response,
)
from azure_integration.foundry.helpers.utils import enrich_with_project
from azure_integration.foundry.kinds import ObjectKind
from azure_integration.foundry.models.responses import (
    TERMINAL_EVENTS,
    Response,
    ResponsesSseEvent,
)

COMPLETED_STATUS_LABEL = "Response completed"
FAILED_STATUS_LABEL = "Response failed"
INVOCATION_SUBMITTED_STATUS_LABEL = "Invoke submitted"


async def sync_invoke_catalog_for_run(
    run: IntegrationRun,
    *,
    response_id: str,
    response_body: dict[str, Any] | None,
    client: FoundryHttpClient | None = None,
) -> None:
    scope = invoke_scope_from_run(run)
    if scope is None:
        return
    project_endpoint, project_id, agent_id = scope
    props = run.output if isinstance(run, WorkflowNodeRun) else run.execution_properties
    conversation_id = str(props.get("conversationId") or "").strip()

    async def _sync_with(foundry_client: FoundryHttpClient) -> None:
        async def _upsert(kind: str, raw: dict[str, Any]) -> None:
            row = dict(raw)
            if agent_id:
                row["__foundryAgentId"] = agent_id
            await ocean.register_raw(
                kind,
                [
                    enrich_with_project(
                        row, project_endpoint=project_endpoint, project_id=project_id
                    )
                ],
            )

        try:
            if conversation_id:
                body = await ConversationsExporter(foundry_client).get_resource(
                    SingleConversationOptions(
                        project_endpoint=project_endpoint,
                        project_id=project_id,
                        resource_id=conversation_id,
                        endpoint_scope=(
                            EndpointScope.AGENT if agent_id else EndpointScope.PROJECT
                        ),
                        agent_id=agent_id,
                    )
                )
                if isinstance(body, dict):
                    enrich_with_latest_response(
                        body, Response.from_invoke(response_body, response_id)
                    )
                    await _upsert(ObjectKind.FOUNDRY_CONVERSATION, body)
            if response_id:
                raw = (
                    dict(response_body)
                    if isinstance(response_body, dict)
                    else {"id": response_id}
                )
                raw.setdefault("id", response_id)
                await _upsert(ObjectKind.FOUNDRY_RESPONSE, raw)
        except Exception as error:
            logger.warning(f"Foundry invoke catalog sync failed: {error}")
            await ocean.port_client.post_run_log(
                run,
                f"Catalog sync failed (continuing): {error}",
                level="WARNING",
                should_raise=False,
            )

    if client is not None:
        await _sync_with(client)
        return
    async with foundry_client_for_run(run) as foundry_client:
        await _sync_with(foundry_client)


async def complete_invoke_run_for_response(
    run: IntegrationRun,
    *,
    response_id: str,
    response_body: dict[str, Any] | None,
    success: bool,
    source: str,
    status_label: str | None = None,
    message: str | None = None,
    keep_stream: bool = False,
) -> bool:
    """Attach usage/output and close the wf run. Returns False if already terminal."""
    if not ocean.port_client.is_run_in_progress(run):
        return False

    if isinstance(run, WorkflowNodeRun):
        try:
            run_payload = Response.model_validate(response_body or {}).run_output(
                response_id=response_id
            )
        except ValidationError:
            run_payload = {"responseId": response_id}
        run.output = {**run.output, **run_payload}

    if not keep_stream:
        from azure_integration.foundry.stream_manager import get_stream_manager

        await get_stream_manager().untrack_for_run(run.id)

    await sync_invoke_catalog_for_run(
        run, response_id=response_id, response_body=response_body
    )

    logger.info(
        f"Completing run {run.id} from {source} "
        f"(response {response_id}, success={success})"
    )
    await ocean.port_client.report_run_completed(
        run,
        success,
        status_label=status_label
        or (COMPLETED_STATUS_LABEL if success else FAILED_STATUS_LABEL),
        message=message,
        should_raise=False,
        should_log=False,
    )
    return True


async def complete_invoke_run_from_webhook(
    run: IntegrationRun, *, event_type: str, response_id: str
) -> bool:
    await asyncio.sleep(3)
    scope = invoke_scope_from_run(run)
    if scope is None:
        logger.error(
            f"Cannot complete invoke run {run.id}: projectEndpoint unresolved "
            f"(response {response_id})"
        )
        await ocean.port_client.report_run_completed(
            run, False, status_label=FAILED_STATUS_LABEL, should_log=False
        )
        return False

    project_endpoint, project_id, agent_id = scope
    async with foundry_client_for_run(run) as client:
        body = await ResponsesExporter(client).get_resource(
            SingleResponseOptions(
                project_endpoint=project_endpoint,
                project_id=project_id,
                resource_id=response_id,
                endpoint_scope=EndpointScope.AGENT,
                agent_id=agent_id,
            )
        )
    if body is None:
        logger.warning(
            f"Foundry GET returned no body for response {response_id} "
            f"(run {run.id}); completing without answer/usage"
        )
    success = TERMINAL_EVENTS.get(event_type, False)
    failure_message: str | None = None
    if not success and isinstance(body, dict):
        failure_message = Response.model_validate(body).failure_message()
    return await complete_invoke_run_for_response(
        run,
        response_id=response_id,
        response_body=body,
        success=success,
        message=failure_message,
        source=f"Foundry webhook {event_type}",
    )


async def complete_invoke_run_from_sse(
    run: IntegrationRun, parsed: ResponsesSseEvent
) -> bool:
    success = TERMINAL_EVENTS.get(parsed.type)
    if success is None:
        return False
    bound = run.output.get("responseId") if isinstance(run, WorkflowNodeRun) else None
    response_id = parsed.response_id or (str(bound) if bound else "")
    if not response_id:
        return False
    return await complete_invoke_run_for_response(
        run,
        response_id=response_id,
        response_body=(
            parsed.response.model_dump() if parsed.response is not None else None
        ),
        success=success,
        message=parsed.error_message if not success else None,
        source=f"Responses SSE {parsed.type}",
    )
