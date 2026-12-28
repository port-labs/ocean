import asyncio
import ipaddress
import sys
import threading
from contextlib import asynccontextmanager
from typing import Any
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, FastAPI
from loguru import logger
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

import port_ocean.helpers.metric.metric
from port_ocean.cache.base import CacheProvider
from port_ocean.cache.disk import DiskCacheProvider
from port_ocean.cache.memory import InMemoryCacheProvider
from port_ocean.clients.dsp.lifecycle import LifecycleClient
from port_ocean.clients.port.client import PortClient
from port_ocean.config.settings import IntegrationConfiguration
from port_ocean.context.ocean import (
    PortOceanContext,
    initialize_port_ocean_context,
    ocean,
)
from port_ocean.core.handlers.actions.execution_manager import ExecutionManager
from port_ocean.core.handlers.resync_state_updater import ResyncStateUpdater
from port_ocean.core.integration_definitions.syncer import sync_definitions
from port_ocean.core.handlers.webhook.processor_manager import (
    LiveEventsProcessorManager,
)
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.core.integrations.mixins.utils import (
    warn_if_deprecated_dsp_settings_overridden,
)
from port_ocean.health import create_health_router, set_ready
from port_ocean.log.sensetive import sensitive_log_filter
from port_ocean.middlewares import request_handler
from port_ocean.config.settings import VaultType
from port_ocean.identity_propagation.oauth_broker.router import register_oauth_broker
from port_ocean.identity_propagation.oauth_broker.providers import OAuth2Provider
from port_ocean.identity_propagation.vault.base import VaultClient, build_vault_client
from port_ocean.identity_propagation.verifier import (
    IdentityTokenVerifier,
    PortIdentityTokenVerifier,
    UnavailableIdentityTokenVerifier,
)
from port_ocean.utils.misc import IntegrationStateStatus, get_integration_version
from port_ocean.utils.repeat import repeat_every
from port_ocean.utils.signal import signal_handler
from port_ocean.version import __integration_version__
from port_ocean.rate_limiting.bootstrap import (
    setup_centralized_rate_limiter,
    teardown_centralized_rate_limiter,
)
from port_ocean.rate_limiting.centralized_rate_limiter import CentralizedRateLimiter

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class Ocean:
    def __init__(
        self,
        app: FastAPI | None = None,
        integration_class: Callable[[PortOceanContext], BaseIntegration] | None = None,
        integration_router: APIRouter | None = None,
        config_factory: type[BaseModel] | None = None,
        config_override: dict[str, Any] | None = None,
        integration_root: Path | None = None,
    ):
        initialize_port_ocean_context(self)
        self.integration_root = (
            integration_root.resolve() if integration_root is not None else None
        )
        self.fast_api_app = app or FastAPI()
        self.fast_api_app.middleware("http")(request_handler)

        self.config = IntegrationConfiguration(
            integration_config_model=config_factory,
            **(config_override or {}),
        )
        self._warn_non_default_ssl_settings()
        warn_if_deprecated_dsp_settings_overridden(self.config)
        # add the integration sensitive configuration to the sensitive patterns to mask out
        sensitive_log_filter.hide_sensitive_strings(
            *self.config.get_sensitive_fields_data()
        )
        self.integration_router = integration_router or APIRouter()

        self.port_client = PortClient(
            base_url=str(self.config.port.base_url),
            client_id=self.config.port.client_id,
            client_secret=self.config.port.client_secret,
            integration_identifier=self.config.integration.identifier,
            integration_type=self.config.integration.type,
            integration_version=self._resolved_integration_version(),
            feature_flags_cache_ttl_seconds=self.config.port.feature_flags_cache_ttl_seconds,
            blueprint_cache_ttl_seconds=self.config.port.blueprint_cache_ttl_seconds,
        )
        self.cache_provider: CacheProvider = self._get_caching_provider()
        self.metrics = port_ocean.helpers.metric.metric.Metrics(
            metrics_settings=self.config.metrics,
            integration_configuration=self.config.integration,
            port_client=self.port_client,
            is_self_hosted=not self.is_saas(),
        )
        self.metrics.execution_mode = "single_process"

        self.webhook_manager = LiveEventsProcessorManager(
            self.integration_router,
            signal_handler,
            max_event_processing_seconds=self.config.max_event_processing_seconds,
            max_wait_seconds_before_shutdown=self.config.max_wait_seconds_before_shutdown,
        )

        self.execution_manager = ExecutionManager(
            webhook_manager=self.webhook_manager,
            signal_handler=signal_handler,
            workers_count=self.config.actions_processor.workers_count,
            runs_buffer_high_watermark=self.config.actions_processor.runs_buffer_high_watermark,
            poll_check_interval_seconds=self.config.actions_processor.poll_check_interval_seconds,
            visibility_timeout_ms=self.config.actions_processor.visibility_timeout_ms,
            max_wait_seconds_before_shutdown=self.config.max_wait_seconds_before_shutdown,
            max_runs_buffer_util_pct_per_action=self.config.actions_processor.max_runs_buffer_util_pct_per_action,
        )

        self.integration = (
            integration_class(ocean) if integration_class else BaseIntegration(ocean)
        )
        self._register_integration_action_executors()

        self.resync_state_updater = ResyncStateUpdater(
            self.port_client, self.config.scheduled_resync_interval
        )
        self.lifecycle_client: LifecycleClient = LifecycleClient(
            auth=self.port_client.auth,
        )

        self.identity_verifier: IdentityTokenVerifier = (
            UnavailableIdentityTokenVerifier()
        )
        self.vault_client: VaultClient | None = None
        self.oauth_provider: OAuth2Provider | None = None

        if self.config.identity_propagation.enabled:
            if not self.config.actions_processor.enabled:
                raise ValueError(
                    "Identity propagation requires actions processing to be enabled. "
                    "Set OCEAN__ACTIONS_PROCESSOR__ENABLED=true or disable "
                    "identity propagation."
                )
            self.vault_client = build_vault_client(
                self.config.identity_propagation.vault
            ) or getattr(self, "vault_client", None)
            self.identity_verifier = PortIdentityTokenVerifier()
            if self.vault_client is None:
                raise ValueError(
                    "Identity propagation enabled but no vault client configured."
                )
            self._is_port_vault = (
                self.config.identity_propagation.vault.type == VaultType.port
            )

        self.centralized_rate_limiter: CentralizedRateLimiter | None = None

        self.app_initialized = False
        self._status_heartbeat_task: asyncio.Task[None] | None = None
        self._definitions_sync_task: asyncio.Task[None] | None = None

        if self.config.event_listener.should_resync:
            signal_handler.register(self._report_resync_aborted, priority=100)
        signal_handler.register(self._stop_status_heartbeat, priority=90)
        signal_handler.register(self._stop_definitions_sync, priority=90)

    def bind_integration_root(self, path: str | Path) -> None:
        """Set the integration directory (``ocean sail PATH`` does not chdir)."""
        self.integration_root = Path(path).resolve()
        version = self._resolved_integration_version()
        self.port_client.integration_version = version
        self.port_client.auth.integration_version = version

    def _resolved_integration_version(self) -> str:
        root = self.integration_root or Path(".")
        return get_integration_version(root) or __integration_version__

    def _definitions_sync_root(self) -> Path:
        return self.integration_root or Path(".")

    def _register_integration_action_executors(self) -> None:
        # The integration's action_executors are the single source of truth for
        # which executors run; they are registered here, not in main.py.
        for executor_cls in self.integration.action_executors:
            ocean.register_action_executor(executor_cls())

    def _warn_non_default_ssl_settings(self) -> None:
        for label, client_ssl in (
            ("Port API", self.config.ssl.port),
            ("Third-party", self.config.ssl.third_party),
        ):
            if not client_ssl.verify:
                description = "verify=false"
            elif not client_ssl.x509.strict:
                description = "x509.strict=false"
            else:
                continue
            logger.warning(f"{label} SSL settings are non-default ({description}). ")

    async def _report_resync_aborted(self) -> None:
        """
        Report resync status as aborted when the app receives a kill signal.
        This ensures Port is notified that the integration was interrupted.
        """
        try:
            if self.resync_state_updater:
                current_integration = await self.port_client.get_current_integration()
                current_status = (
                    current_integration.get("resyncState", {}).get("status")
                    if current_integration
                    else None
                )
                if current_status == IntegrationStateStatus.Running.value:
                    await self.resync_state_updater.update_after_resync(
                        status=IntegrationStateStatus.Aborted
                    )
                    logger.info(
                        "Graceful shutdown completed - sync state set to aborted"
                    )
                    resync_id = self.metrics.event_id.strip()
                    if resync_id:
                        await self.lifecycle_client.notify_resync_aborted(
                            resync_id=resync_id,
                            integration_id=self.config.integration.identifier,
                            integration_type=self.config.integration.type,
                        )
                else:
                    logger.info(
                        "Graceful shutdown completed - sync was already completed, status unchanged"
                    )
        except Exception as e:
            logger.warning(f"Error during graceful shutdown: {e}")

    async def _stop_status_heartbeat(self) -> None:
        if self._status_heartbeat_task is not None:
            self._status_heartbeat_task.cancel()
            try:
                await self._status_heartbeat_task
            except asyncio.CancelledError:
                pass
            self._status_heartbeat_task = None

    def _start_definitions_sync(self) -> None:
        """Sync the integration's definitions in the background.

        Never raises and never delays startup.
        """

        async def sync() -> None:
            try:
                await sync_definitions(
                    self.port_client,
                    type(self.integration),
                    self._definitions_sync_root(),
                    self._resolved_integration_version(),
                )
            except Exception as error:
                logger.warning(f"Syncing integration definitions failed: {error!r}")

        self._definitions_sync_task = asyncio.create_task(sync())

    async def _stop_definitions_sync(self) -> None:
        if self._definitions_sync_task is not None:
            self._definitions_sync_task.cancel()
            try:
                await self._definitions_sync_task
            except asyncio.CancelledError:
                pass
            self._definitions_sync_task = None

    def _get_caching_provider(self) -> CacheProvider:
        if self.config.caching_storage_mode:
            caching_type_to_provider = {
                DiskCacheProvider.STORAGE_TYPE: DiskCacheProvider,
                InMemoryCacheProvider.STORAGE_TYPE: InMemoryCacheProvider,
            }
            if self.config.caching_storage_mode in caching_type_to_provider:
                return caching_type_to_provider[self.config.caching_storage_mode]()

        return InMemoryCacheProvider()

    def is_saas(self) -> bool:
        return self.config.runtime.is_saas_runtime

    async def _setup_scheduled_resync(
        self,
    ) -> None:
        async def execute_resync_all() -> None:
            await self.resync_state_updater.update_before_resync()
            logger.info("Starting a new scheduled resync")
            try:
                successed = await self.integration.sync_raw_all()
                await self.resync_state_updater.update_after_resync(
                    IntegrationStateStatus.Completed
                    if successed
                    else IntegrationStateStatus.Failed
                )
            except asyncio.CancelledError:
                logger.warning(
                    "resync was cancelled by the scheduled resync, updating state to aborted"
                )
                await self.resync_state_updater.update_after_resync(
                    IntegrationStateStatus.Aborted
                )
            except Exception as e:
                await self.resync_state_updater.update_after_resync(
                    IntegrationStateStatus.Failed
                )
                raise e

        interval = self.config.scheduled_resync_interval
        loop = asyncio.get_event_loop()
        if interval is not None:
            logger.info(
                f"Setting up scheduled resync, the integration will automatically perform a full resync every {interval} minutes)",
                scheduled_interval=interval,
            )
            repeated_function = repeat_every(
                seconds=interval * 60,
                # Not running the resync immediately because the event listener should run resync on startup
                wait_first=True,
            )(
                lambda: threading.Thread(
                    target=lambda: asyncio.run_coroutine_threadsafe(
                        execute_resync_all(), loop
                    )
                ).start()
            )
            await repeated_function()

    async def _setup_status_heartbeat(self) -> None:
        interval = self.config.status_heartbeat_interval_seconds
        logger.info(
            "Starting metrics heartbeat",
            interval_seconds=interval,
        )

        async def heartbeat_loop() -> None:
            while True:
                try:
                    if not self.metrics.event_id.strip():
                        await asyncio.sleep(interval)
                        continue
                    await self.metrics.report_metrics_heartbeat()
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.error(f"Metrics heartbeat failed: {e}")
                await asyncio.sleep(interval)

        self._status_heartbeat_task = asyncio.create_task(heartbeat_loop())

    @property
    def route_prefix(self) -> str:
        return (
            f"/{self.config.path_prefix.strip('/')}" if self.config.path_prefix else ""
        )

    @property
    def base_url(self) -> str:
        integration_config = self.config.integration.config
        if isinstance(integration_config, BaseModel):
            integration_config = integration_config.model_dump(mode="json")
        if integration_config.get("app_host"):
            logger.warning(
                "The OCEAN__INTEGRATION__CONFIG__APP_HOST field is deprecated. Please use the OCEAN__BASE_URL field instead."
            )
        url = self.config.base_url or integration_config.get("app_host")
        if not url:
            return url
        return f"{url.rstrip('/')}{self.route_prefix}" if self.route_prefix else url

    def load_external_oauth_access_token(self) -> str | None:
        if self.config.oauth_access_token_file_path is not None:
            try:
                with open(self.config.oauth_access_token_file_path) as f:
                    return f.read()
            except Exception as e:
                logger.debug(
                    "Failed to load external oauth access token from file",
                    error=str(e),
                    file_path=self.config.oauth_access_token_file_path,
                )
        return None

    @staticmethod
    def _is_public_url(url: str) -> bool:
        try:
            host = urlparse(url).hostname or ""
        except Exception:
            return False
        if host in _LOOPBACK_HOSTS or host.endswith(".local"):
            return False
        try:
            addr = ipaddress.ip_address(host)
            return addr.is_global
        except ValueError:
            return True  # hostname, not an IP - assume public

    async def _register_addons(self) -> None:
        if self.base_url and self.config.event_listener.should_process_webhooks:
            await self.webhook_manager.start_processing_event_messages()
        else:
            logger.warning(
                "No base URL provided, or webhook processing is disabled is this event listener, skipping webhook processing"
            )

        if (
            self.config.actions_processor.enabled
            and self.config.event_listener.should_run_actions
        ):
            await self.execution_manager.start_processing_action_runs()
        else:
            logger.warning(
                "Execution agent is not enabled, or actions processing is disabled in this event listener, skipping execution agent setup"
            )

        if self.config.identity_propagation.enabled and not getattr(
            self, "_is_port_vault", False
        ):
            # The port vault type delegates token storage and exchange to
            # Port's identity-propagation service; the local OAuth broker is not needed and
            # oauthBrokerUrl must not be registered.
            if self.base_url and self._is_public_url(self.base_url):
                broker_url = f"{self.base_url}/v1/oauth-broker/authorize"
                await self.port_client.patch_integration(oauth_broker_url=broker_url)
                logger.info("Registered OAuth broker URL", url=broker_url)
            else:
                logger.warning(
                    "Identity propagation enabled but OCEAN__BASE_URL is not a publicly reachable URL. "
                    "OAuth broker will not be registered. Workflow runs requiring user authentication will fail."
                )

    def initialize_app(self) -> None:
        self.fast_api_app.include_router(
            self.integration_router, prefix=f"{self.route_prefix}/integration"
        )
        self.fast_api_app.include_router(
            self.metrics.create_mertic_router(), prefix=f"{self.route_prefix}/metrics"
        )
        self.fast_api_app.include_router(
            create_health_router(), prefix=f"{self.route_prefix}/health"
        )
        if self.config.identity_propagation.enabled and not getattr(
            self, "_is_port_vault", False
        ):
            register_oauth_broker()

        @asynccontextmanager
        async def lifecycle(_: FastAPI) -> AsyncIterator[None]:
            try:
                org_id = await self.port_client.get_org_id()
                await setup_centralized_rate_limiter(
                    self,
                    self.config.centralized_rate_limiter,
                    org_id=org_id,
                )
                self._start_definitions_sync()
                await self.integration.start()
                await self._register_addons()
                await self._setup_status_heartbeat()
                await self._setup_scheduled_resync()
                set_ready(True)
                yield None
            except Exception:
                logger.exception("Integration had a fatal error. Shutting down.")
                logger.complete()
                sys.exit("Server stopped")
            finally:
                await signal_handler.exit()
                await teardown_centralized_rate_limiter(self)

        self.fast_api_app.router.lifespan_context = lifecycle
        self.app_initialized = True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.app_initialized:
            self.initialize_app()

        await self.fast_api_app(scope, receive, send)
