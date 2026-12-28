import asyncio
from functools import cached_property

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from clients.client_factory import create_github_client
from clients.github_client import GitHubClient
from clients.models import AgentTask
from clients.retry_transport import GitHubRetryTransport
from kinds import ObjectKind

# Of 60 per minute. A start takes one request, and few runs start at once.
MIN_REMAINING_REQUESTS = 5
CATALOG_TIMEOUT_SECONDS = 60.0
ACCESS_HINT = (
    "Check the names you gave, and that githubToken can access the repository "
    "with the permission 'Agent tasks: Read and write'."
)


class CopilotActionError(ActionExecutionError):
    DEFAULT_STATUS_LABEL = "Copilot error"

    @classmethod
    def from_http_error(
        cls, error: httpx.HTTPError, prefix: str, status_label: str | None = None
    ) -> "CopilotActionError":
        if not isinstance(error, httpx.HTTPStatusError):
            return cls(f"{prefix}: {error!r}", status_label)
        response = error.response
        message = f"{prefix}: {_response_detail(response)}"
        if response.status_code in (
            403,
            404,
        ) and not GitHubRetryTransport.is_rate_limit_response(response):
            message = f"{message.rstrip('.')}. {ACCESS_HINT}"
        return cls(message, status_label)


def _response_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and body.get("message"):
        return str(body["message"])
    return response.text.strip() or f"HTTP {response.status_code}"


class AbstractCopilotExecutor(AbstractExecutor):
    """Base executor for GitHub Copilot actions."""

    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    # Built on first use: executors are created before main.py runs.
    @cached_property
    def client(self) -> GitHubClient:
        return create_github_client()

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return await self.get_remaining_seconds_until_rate_limit(run) > 0

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return self.client.agent_tasks_budget.seconds_until_available(
            MIN_REMAINING_REQUESTS
        )

    async def upsert_task(
        self, run: IntegrationRun, owner: str, repo: str, task: AgentTask
    ) -> None:
        """Best-effort catalog upsert of the task and any sessions it came with."""
        try:
            # Looking up users can wait for GitHub's hourly limit.
            async with asyncio.timeout(CATALOG_TIMEOUT_SECONDS):
                raw = await self.client.enrich_agent_task(task, owner, repo)
                await ocean.register_raw(ObjectKind.COPILOT_AGENT_TASK, [raw])
                if task.sessions:
                    sessions = await self.client.enrich_agent_sessions(
                        task.sessions, raw
                    )
                    await ocean.register_raw(ObjectKind.COPILOT_AGENT_SESSION, sessions)
        except Exception as error:
            message = (
                f"Failed to upsert the task into the catalog (continuing): {error!r}"
            )
            logger.warning(message)
            await ocean.port_client.post_run_log(run, message, level="WARNING")
