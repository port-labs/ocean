from typing import TYPE_CHECKING, Any, TypeVar, Union
from collections.abc import Callable

from fastapi import APIRouter
from port_ocean.helpers.metric.metric import Metrics
from pydantic import BaseModel
from werkzeug.local import LocalProxy

from port_ocean.clients.port.types import UserAgentType

from port_ocean.core.models import Entity, EventListenerType
from port_ocean.core.ocean_types import (
    RESYNC_EVENT_LISTENER,
    START_EVENT_LISTENER,
    RawEntityDiff,
    EntityDiff,
    BEFORE_RESYNC_EVENT_LISTENER,
    AFTER_RESYNC_EVENT_LISTENER,
    INCREMENTAL_EVENT_LISTENER,
    ON_PROBE_EVENT_LISTENER,
)
from port_ocean.exceptions.context import (
    PortOceanContextNotFoundError,
    PortOceanContextAlreadyInitializedError,
)

if TYPE_CHECKING:
    from port_ocean.config.settings import IntegrationConfiguration
    from port_ocean.core.integrations.base import BaseIntegration
    from port_ocean.ocean import Ocean
    from port_ocean.clients.port.client import PortClient
    from port_ocean.rate_limiting.centralized_rate_limiter import CentralizedRateLimiter
    from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
    from port_ocean.identity_propagation.oauth_broker.providers import OAuth2Provider

from loguru import logger

SettingsModel = TypeVar("SettingsModel", bound=BaseModel)


class PortOceanContext:
    def __init__(self, app: Union["Ocean", None]) -> None:
        self._app = app

    @property
    def app(self) -> "Ocean":
        if self._app is None:
            raise PortOceanContextNotFoundError(
                "You must first initialize PortOcean in order to use it"
            )
        return self._app

    @property
    def metrics(self) -> Metrics:
        return self.app.metrics

    @property
    def initialized(self) -> bool:
        return self._app is not None

    @property
    def config(self) -> "IntegrationConfiguration":
        return self.app.config

    @property
    def router(self) -> APIRouter:
        return self.app.integration_router

    @property
    def integration(self) -> "BaseIntegration":
        return self.app.integration

    @property
    def integration_config(self) -> dict[str, Any]:
        if isinstance(self.app.config.integration.config, BaseModel):
            return self.app.config.integration.config.model_dump(mode="json")
        return self.app.config.integration.config

    def settings_as(self, model: type[SettingsModel]) -> SettingsModel:
        """The integration's settings as *model*, the instance Ocean parsed.

        Takes the model and checks it rather than returning ``BaseModel`` for
        the caller to cast: a cast to the wrong model type-checks and only
        surfaces as an AttributeError inside a handler.

        Unlike ``integration_config``, which dumps a fresh dict per call, this
        is the parsed instance Ocean validated at startup. Mutating it mutates
        process-wide state.
        """
        config = self.app.config.integration.config
        if not isinstance(config, model):
            raise TypeError(
                f"integration settings are {type(config).__name__}, not "
                f"{model.__name__}. The model is the integration's "
                "IntegrationConfigClass, or one built from .port/spec.json when "
                "that class does not resolve."
            )
        return config

    @property
    def port_client(self) -> "PortClient":
        return self.app.port_client

    @property
    def centralized_rate_limiter(self) -> "CentralizedRateLimiter | None":
        return self.app.centralized_rate_limiter

    @property
    def event_listener_type(self) -> EventListenerType:
        return self.app.config.event_listener.type

    def on_resync(
        self,
        kind: str | None = None,
    ) -> Callable[[RESYNC_EVENT_LISTENER | None], RESYNC_EVENT_LISTENER | None]:
        def wrapper(
            function: RESYNC_EVENT_LISTENER | None,
        ) -> RESYNC_EVENT_LISTENER | None:
            if not self.app.config.event_listener.should_resync:
                logger.debug(
                    f"Using event listener {self.app.config.event_listener.type}, which shouldn't perform any resyncs. Skipping resyncs setup..."
                )
                return None
            return self.integration.on_resync(function, kind)

        return wrapper

    def on_start(self) -> Callable[[START_EVENT_LISTENER], START_EVENT_LISTENER]:
        def wrapper(function: START_EVENT_LISTENER) -> START_EVENT_LISTENER:
            return self.integration.on_start(function)

        return wrapper

    def on_resync_start(
        self,
    ) -> Callable[
        [BEFORE_RESYNC_EVENT_LISTENER | None], BEFORE_RESYNC_EVENT_LISTENER | None
    ]:
        def wrapper(
            function: BEFORE_RESYNC_EVENT_LISTENER | None,
        ) -> BEFORE_RESYNC_EVENT_LISTENER | None:
            if not self.app.config.event_listener.should_resync:
                logger.debug(
                    f"Using event listener {self.app.config.event_listener.type}, which shouldn't perform any resyncs. Skipping resyncs setup..."
                )
                return None
            return self.integration.on_resync_start(function)

        return wrapper

    def on_resync_complete(
        self,
    ) -> Callable[
        [AFTER_RESYNC_EVENT_LISTENER | None], AFTER_RESYNC_EVENT_LISTENER | None
    ]:
        def wrapper(
            function: AFTER_RESYNC_EVENT_LISTENER | None,
        ) -> AFTER_RESYNC_EVENT_LISTENER | None:
            if not self.app.config.event_listener.should_resync:
                logger.debug(
                    f"Using event listener {self.app.config.event_listener.type}, which shouldn't perform any resyncs. Skipping resyncs setup..."
                )
                return None
            return self.integration.on_resync_complete(function)

        return wrapper

    def on_incremental_resync(
        self,
        kind: str | None = None,
    ) -> Callable[
        [INCREMENTAL_EVENT_LISTENER | None], INCREMENTAL_EVENT_LISTENER | None
    ]:
        def wrapper(
            function: INCREMENTAL_EVENT_LISTENER | None,
        ) -> INCREMENTAL_EVENT_LISTENER | None:
            return (
                self.integration.on_incremental_resync(function, kind)
                if self.app.config.integration.incremental_sync_enabled
                else None
            )

        return wrapper

    def on_probe(self) -> Callable[[ON_PROBE_EVENT_LISTENER], ON_PROBE_EVENT_LISTENER]:
        def wrapper(function: ON_PROBE_EVENT_LISTENER) -> ON_PROBE_EVENT_LISTENER:
            return self.integration.on_probe(function)

        return wrapper

    async def update_raw_diff(
        self,
        kind: str,
        raw_diff: RawEntityDiff,
        user_agent_type: UserAgentType = UserAgentType.exporter,
    ) -> None:
        await self.integration.update_raw_diff(kind, raw_diff, user_agent_type)

    async def update_diff(
        self,
        diff: EntityDiff,
        user_agent_type: UserAgentType = UserAgentType.exporter,
    ) -> None:
        await self.integration.update_diff(diff, user_agent_type)

    async def register_raw(
        self,
        kind: str,
        change: list[dict[str, Any]],
        user_agent_type: UserAgentType = UserAgentType.exporter,
    ) -> None:
        await self.integration.register_raw(kind, change, user_agent_type)

    async def unregister_raw(
        self,
        kind: str,
        change: list[dict[str, Any]],
        user_agent_type: UserAgentType = UserAgentType.exporter,
    ) -> None:
        await self.integration.unregister_raw(kind, change, user_agent_type)

    async def register(
        self,
        entities: list[Entity],
        user_agent_type: UserAgentType = UserAgentType.exporter,
    ) -> None:
        await self.integration.register(entities, user_agent_type)

    async def unregister(
        self,
        entities: list[Entity],
        user_agent_type: UserAgentType = UserAgentType.exporter,
    ) -> None:
        await self.integration.unregister(entities, user_agent_type)

    async def sync(
        self, entities: list[Entity], user_agent_type: UserAgentType
    ) -> None:
        await self.integration.sync(entities, user_agent_type)

    async def sync_raw_all(self) -> None:
        await self.integration.sync_raw_all(trigger_type="manual")

    def add_webhook_processor(self, path: str, processor: type) -> None:
        """
        Registers a webhook processor for a specific path.

        Args:
            path: The path to register the webhook processor for.
            processor: The processor to register.
        Examples:
            >>> from port_ocean.context.ocean import ocean
            >>> from port_ocean.core.handlers.webhook import AbstractWebhookProcessor
            >>> from port_ocean.core.handlers.webhook import WebhookEvent
            >>> class MyWebhookProcessor(AbstractWebhookProcessor):
            ...     async def authenticate(self, payload: EventPayload, headers: EventHeaders) -> bool:
            ...         return True
            ...     async def validate_payload(self, payload: EventPayload) -> bool:
            ...         return True
            ...     async def handle_event(self, payload: EventPayload) -> None:
            ...         pass
            >>> def events_filter(event: WebhookEvent) -> bool:
            ...     return True
            >>> ocean.add_webhook_processor('/my-webhook', MyWebhookProcessor, events_filter)
        Raises:
            ValueError: If the processor does not extend AbstractWebhookProcessor.
        """
        self.app.webhook_manager.register_processor(path, processor)

    def register_action_executor(self, executor: "AbstractExecutor") -> None:
        # WEBHOOKS_ONLY (live-events) still needs executors registered so their
        # completion webhook processors (e.g. workflow_run finished) are wired.
        if (
            not self.app.config.event_listener.should_run_actions
            and self.app.config.event_listener.type != EventListenerType.WEBHOOKS_ONLY
        ):
            logger.debug(
                f"Using event listener {self.app.config.event_listener.type}, which shouldn't run actions. Skipping action executor setup..."
            )
            return
        self.app.execution_manager.register_executor(executor)

    def register_oauth_provider(self, provider: "OAuth2Provider") -> None:
        """Register a fully-built OAuth provider for identity propagation.

        Each Ocean process hosts exactly one integration, so there is exactly
        one provider.  The integration constructs the provider with its own
        URLs and credentials, then hands it here.  Core never parses
        provider-specific config.

        Call once at startup from the integration's ``oauth/registry.py``.
        """
        from port_ocean.exceptions.identity_propagation import (
            DuplicateOAuthProviderError,
        )

        if not self.app.config.identity_propagation.enabled:
            logger.debug(
                "Identity propagation is disabled; ignoring OAuth provider registration"
            )
            return

        if self.app.oauth_provider is not None:
            raise DuplicateOAuthProviderError(
                "An OAuth provider is already registered for this process - "
                "each Ocean process hosts exactly one integration and one provider"
            )

        self.app.oauth_provider = provider
        logger.info(
            "OAuth provider registered for identity propagation",
            target=provider.target,
        )


_port_ocean: PortOceanContext = PortOceanContext(None)


def initialize_port_ocean_context(ocean_app: "Ocean") -> None:
    global _port_ocean

    if _port_ocean.initialized:
        raise PortOceanContextAlreadyInitializedError(
            "PortOcean context is already initialized"
        )
    _port_ocean = PortOceanContext(app=ocean_app)


ocean: PortOceanContext = LocalProxy(lambda: _port_ocean)  # type: ignore
