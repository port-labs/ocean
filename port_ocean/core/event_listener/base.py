import asyncio
from abc import abstractmethod
from typing import TypedDict, Any
from collections.abc import Callable, Awaitable

from loguru import logger
from pydantic import ConfigDict

from port_ocean.config.base import BaseOceanModel
from port_ocean.context.event import event
from port_ocean.core.models import EventListenerType
from port_ocean.exceptions.context import EventContextNotFoundError
from port_ocean.utils.signal import signal_handler
from port_ocean.context.ocean import ocean
from port_ocean.utils.misc import IntegrationStateStatus


class EventListenerEvents(TypedDict):
    """
    A dictionary containing event types and their corresponding event handlers.
    """

    on_resync: Callable[[dict[Any, Any]], Awaitable[bool]]


class BaseEventListener:
    def __init__(
        self,
        events: EventListenerEvents,
    ):
        self.events = events

    async def start(self) -> None:
        signal_handler.register(self._stop)
        await self._start()

    @abstractmethod
    async def _start(self) -> None:
        pass

    def _stop(self) -> None:
        """
        Can be used for event listeners that need cleanup before exiting.
        """
        pass

    async def _before_resync(self) -> None:
        """
        Can be used for event listeners that need to perform some action before resync.
        """
        await ocean.app.resync_state_updater.update_before_resync()

    async def _after_resync(self) -> None:
        """
        Can be used for event listeners that need to perform some action after resync.
        """
        await ocean.app.resync_state_updater.update_after_resync()

    async def _on_resync_failure(self, e: Exception) -> None:
        """
        Can be used for event listeners that need to handle resync failures.
        """
        await ocean.app.resync_state_updater.update_after_resync(
            IntegrationStateStatus.Failed
        )

    def _should_mark_aborted_on_cancel(self) -> bool:
        if ocean.app.resync_state_updater.supersede_in_progress:
            return False
        try:
            if event.aborted and not event.external_abort:
                return False
        except EventContextNotFoundError:
            pass
        return True

    async def _resync(
        self,
        resync_args: dict[Any, Any],
    ) -> None:
        """
        Triggers the "on_resync" event.
        """
        await self._before_resync()
        try:
            resync_succeeded = await self.events["on_resync"](resync_args)
            if resync_succeeded:
                await self._after_resync()
            else:
                await self._on_resync_failure(Exception("Resync failed"))
        except asyncio.CancelledError:
            if self._should_mark_aborted_on_cancel():
                logger.info(
                    "Resync was cancelled, updating state to Aborted",
                )
                await ocean.app.resync_state_updater.update_after_resync(
                    IntegrationStateStatus.Aborted
                )
            raise
        except Exception as e:
            await self._on_resync_failure(e)
            raise e


class EventListenerSettings(BaseOceanModel):
    model_config = ConfigDict(extra="allow")

    type: EventListenerType
    should_resync: bool = True
    should_process_webhooks: bool = True
    should_run_actions: bool = True

    def get_changelog_destination_details(self) -> dict[str, Any]:
        """
        Returns the changelog destination configuration for the event listener.
        By default, returns an empty dict. Only KAFKA and WEBHOOK event listeners need to override this
        to provide their specific changelog destination details.

        Returns:
            dict[str, Any]: The changelog destination configuration. For example:
                - KAFKA returns {"type": "KAFKA"}
                - WEBHOOK returns {"type": "WEBHOOK", "url": "https://example.com/resync"}
                - Other event listeners return {}
        """
        return {}
