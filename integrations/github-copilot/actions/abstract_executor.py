import asyncio
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from functools import cached_property
from typing import Any, Literal

import httpx
from loguru import logger
from port_ocean.context.event import EventType, event_context
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun

from actions.exceptions import CopilotActionError
from clients.client_factory import create_github_client
from clients.exceptions import OrganizationNotFoundError
from clients.github_client import GitHubClient
from clients.retry_transport import is_rate_limit_response, rate_limit_wait_seconds

MAX_RATE_LIMIT_RETRIES = 3


@contextmanager
def copilot_errors(
    prefix: str,
    status_label: str | None = None,
    hints: Mapping[int, str] | None = None,
) -> Iterator[None]:
    """Turn the client's expected failures into a ``CopilotActionError``."""
    try:
        yield
    except httpx.HTTPStatusError as error:
        raise CopilotActionError.from_response(
            error.response, prefix, status_label, hints
        ) from error
    except httpx.TimeoutException as error:
        raise CopilotActionError(
            f"{prefix}: GitHub didn't answer in time", status_label=status_label
        ) from error
    except httpx.RequestError as error:
        raise CopilotActionError(
            f"{prefix}: could not reach GitHub ({type(error).__name__})",
            status_label=status_label,
        ) from error
    # The client raises ValueError when githubOrganization isn't set.
    except (OrganizationNotFoundError, ValueError) as error:
        raise CopilotActionError(
            f"{prefix}: {error}", status_label=status_label
        ) from error


class AbstractCopilotExecutor(AbstractExecutor):
    """Base executor for GitHub Copilot actions."""

    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    # Built on first use: executors are created before main.py runs.
    @cached_property
    def client(self) -> GitHubClient:
        return create_github_client()

    # Rate limits are handled where they happen, by retry_when_rate_limited.
    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0.0

    async def post_log(
        self,
        run: IntegrationRun,
        message: str,
        level: Literal["INFO", "WARNING", "ERROR", "DEBUG"] = "INFO",
        status_label: str | None = None,
    ) -> None:
        """Post a run log. A failure is only logged, and never fails the run."""
        try:
            await ocean.port_client.post_run_log(
                run,
                message,
                level=level,
                status_label=status_label,
                should_raise=False,
            )
        # For an ActionRun a network error raises despite should_raise=False.
        except Exception as error:
            logger.warning(f"Failed to post a run log: {error}")

    async def retry_when_rate_limited[T](
        self, run: IntegrationRun, call: Callable[[], Awaitable[T]]
    ) -> T:
        """
        Await ``call()``, and again after GitHub's wait when it is rate limited.

        Every other error is raised at once: after a timeout or 5xx the task may
        have started, and a retry could start a second paid task.
        """
        for attempt in range(1, MAX_RATE_LIMIT_RETRIES + 1):
            try:
                return await call()
            except httpx.HTTPStatusError as error:
                if not is_rate_limit_response(error.response):
                    raise
                wait = rate_limit_wait_seconds(error.response.headers, attempt)
                await self.post_log(
                    run,
                    f"GitHub's rate limit is exceeded, retrying in {wait:.0f} seconds",
                    level="WARNING",
                    status_label="Rate limited",
                )
                await asyncio.sleep(wait)
        return await call()

    async def register_entity(
        self, kind: str, raws: list[dict[str, Any]], run: IntegrationRun
    ) -> None:
        """Best-effort upsert of raw objects into the catalog."""
        if not raws:
            return
        try:
            # Port rejects upserts from an ACTION_RUN event, so open a nested one.
            # The config is loaded first: the nested event copies it from the
            # outer one, and entering it fails when the outer one has none.
            await ocean.integration.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            async with event_context(EventType.HTTP_REQUEST, trigger_type="machine"):
                await ocean.register_raw(kind, raws)
        except Exception as error:
            message = f"Failed to upsert {kind} into the catalog (continuing): {error}"
            logger.warning(message)
            await self.post_log(run, message, level="WARNING")
