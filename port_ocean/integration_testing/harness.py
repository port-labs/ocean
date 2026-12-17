import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
from loguru import logger

from port_ocean.bootstrap import create_default_app
from port_ocean.context.event import EventType, event_context
from port_ocean.config.dynamic import default_config_factory
from port_ocean.core.models import IntegrationFeatureFlag
from port_ocean.ocean import Ocean
from port_ocean.helpers.retry import RetryTransport
from port_ocean.integration_testing.port_mock import PortMockResponder
from port_ocean.integration_testing.transport import (
    InterceptTransport,
    RecordingTransport,
)
from port_ocean.utils.misc import get_spec_file, load_module

# Cache config factories by integration path to avoid pydantic
# "duplicate validator" errors when creating multiple Ocean instances
_config_factory_cache: dict[str, Any] = {}


def _flatten_exception_tree(exc: BaseException) -> list[Exception]:
    """Return leaf exceptions from an ExceptionGroup (recursively) or a single error."""
    if isinstance(exc, ExceptionGroup):
        leaves: list[Exception] = []
        for sub in exc.exceptions:
            leaves.extend(_flatten_exception_tree(sub))
        return leaves
    if isinstance(exc, Exception):
        return [exc]
    return []


@dataclass
class ResyncResult:
    upserted_entities: list[dict[str, Any]] = field(default_factory=list)
    deleted_entities: list[dict[str, Any]] = field(default_factory=list)
    errors: list[Exception] = field(default_factory=list)
    reconciliation_success: bool = True
    # Lifecycle notifications with status "failed" (per kind or for the resync).
    # When Ocean processes through the DSP, a failed kind is reported here
    # instead of being raised.
    lifecycle_failures: list[dict[str, Any]] = field(default_factory=list)


class IntegrationTestHarness:
    """Boots an integration with intercepted HTTP transports,
    triggers resync, and collects results."""

    def __init__(
        self,
        integration_path: str,
        port_mapping_config: dict[str, Any],
        third_party_transport: InterceptTransport | RecordingTransport,
        port_blueprints: dict[str, dict[str, Any]] | None = None,
        config_overrides: dict[str, Any] | None = None,
        port_search_entities_response: list[dict[str, Any]] | None = None,
        dsp_enabled: bool = False,
    ) -> None:
        self.integration_path = str(Path(integration_path).resolve())
        self.port_mapping_config = port_mapping_config
        self.third_party_transport = third_party_transport
        self.port_mock = PortMockResponder(
            mapping_config=port_mapping_config,
            blueprints=port_blueprints or {},
            search_entities_response=port_search_entities_response or [],
            feature_flags=(
                [
                    IntegrationFeatureFlag.LAKEHOUSE_ELIGIBLE,
                    IntegrationFeatureFlag.DATA_SOURCE_PROCESSOR_ENABLED,
                ]
                if dsp_enabled
                else []
            ),
        )
        self.config_overrides = config_overrides or {}
        self._ocean: Ocean | None = None
        self._patches: list[Any] = []
        self._pushed_signal_handler: bool = False
        self._inserted_sys_path: bool = False

    async def start(self) -> None:
        """Boot the integration and patch HTTP clients."""
        import port_ocean.context.ocean as ocean_ctx_module
        import port_ocean.utils.signal as signal_module

        # Reset the ocean singleton so we can create a fresh one
        ocean_ctx_module._port_ocean = ocean_ctx_module.PortOceanContext(None)

        # Initialize signal handler if not already initialized
        if signal_module._signal_handler.top is None:
            signal_module._signal_handler.push(signal_module.SignalHandler())
            self._pushed_signal_handler = True

        # Load spec file for config factory (cached to avoid pydantic validator reuse errors)
        if self.integration_path in _config_factory_cache:
            config_factory = _config_factory_cache[self.integration_path]
        else:
            spec_file = get_spec_file(Path(self.integration_path))
            config_factory = None
            if spec_file is not None:
                config_factory = default_config_factory(
                    spec_file.get("configurations", [])
                )
            _config_factory_cache[self.integration_path] = config_factory

        # Build config override with test defaults
        config = {
            "port": {
                "client_id": "test-client-id",
                "client_secret": "test-client-secret",
                "base_url": "http://localhost:5555",
            },
            "event_listener": {"type": "POLLING"},
            "integration": {
                "identifier": "test-integration",
                "type": "test",
            },
            "send_raw_data_examples": False,
            **self.config_overrides,
        }

        self._ocean = create_default_app(self.integration_path, config_factory, config)

        # Now load main.py — this registers @ocean.on_resync handlers
        if self.integration_path not in sys.path:
            sys.path.insert(0, self.integration_path)
            self._inserted_sys_path = True

        main_path = f"{self.integration_path}/main.py"
        load_module(main_path)

        # Patch the HTTP clients with intercepted transports
        self._patch_http_clients()

        # Initialize the integration handlers (entity processor, port app config, state applier)
        await self._ocean.integration.initialize_handlers()

    def _patch_http_clients(self) -> None:
        """Replace both HTTP client singletons with transport-intercepted clients."""
        # Wrap third-party transport with RetryTransport so 429/5xx trigger retries
        # (matches production behavior where http_async_client uses RetryTransport)
        wrapped_third_party = RetryTransport(
            wrapped_transport=self.third_party_transport,
            logger=logger,
        )
        third_party_client = httpx.AsyncClient(transport=wrapped_third_party)

        # Create a client for Port calls
        port_client = httpx.AsyncClient(transport=self.port_mock.transport)

        # Patch the third-party http_async_client
        p1 = patch(
            "port_ocean.utils.async_http._get_http_client_context",
            return_value=third_party_client,
        )
        p1.start()
        self._patches.append(p1)

        # Also patch the module-level LocalStack so existing references work
        import port_ocean.utils.async_http as http_module

        http_module._http_client.push(third_party_client)

        # Patch the Port internal client using three complementary mechanisms:
        # Different parts of the codebase access the client through different paths,
        # so all three are required for complete test coverage.
        import port_ocean.clients.port.utils as port_utils_module

        # Mechanism 1: Push mock client onto LocalStack
        # _get_http_client_context() checks _http_client.top first. If a client exists
        # on the stack, it uses that instead of creating a new one. This handles lazy
        # initialization paths where the function is called after we've pushed our mock.
        port_utils_module._http_client.push(port_client)

        # Mechanism 2: Patch _get_http_client_context function
        # get_internal_http_client() uses a LocalProxy that calls _get_http_client_context.
        # Patching the function ensures that even if the LocalStack is empty or doesn't
        # persist across async fixture boundaries (ContextVar-based LocalStack can lose
        # context in async test fixtures), the patched function returns our mock client.
        p_port = patch(
            "port_ocean.clients.port.utils._get_http_client_context",
            return_value=port_client,
        )
        p_port.start()
        self._patches.append(p_port)

        # Mechanism 3: Direct assignment to port_client.client attribute
        # PortClient.__init__ sets self.client = get_internal_http_client(self) at
        # initialization time, storing the result as an instance attribute. The mixins
        # (EntityClientMixin, IntegrationClientMixin, etc.) also store references to
        # self.client. Direct assignment ensures all these stored references point to
        # the mock client, bypassing any lazy initialization that may have already occurred
        # during Ocean app creation.
        if self._ocean:
            self._ocean.port_client.client = port_client

        # Patch OceanAsyncClient._init_transport so integrations that create
        # their own client instances also get the intercepted transport
        original_init_transport = None
        try:
            from port_ocean.clients.dsp.lifecycle_http import OceanResyncHttpClient
            from port_ocean.helpers.async_client import OceanAsyncClient

            original_init_transport = OceanAsyncClient._init_transport
        except ImportError:
            pass

        if original_init_transport is not None:
            test_transport = self.third_party_transport
            port_transport = self.port_mock.transport

            def _patched_init_transport(
                self_client: Any,
                transport: Any = None,
                **kwargs: Any,
            ) -> Any:
                # Respect caller-provided transport if explicitly passed
                if transport is not None:
                    return original_init_transport(
                        self_client, transport=transport, **kwargs
                    )
                # The lifecycle client talks to Port, not to the third party
                if isinstance(self_client, OceanResyncHttpClient):
                    return port_transport
                # Use test transport when no transport is provided
                return test_transport

            p2 = patch.object(
                OceanAsyncClient,
                "_init_transport",
                _patched_init_transport,
            )
            p2.start()
            self._patches.append(p2)

    async def trigger_resync(self) -> ResyncResult:
        """Trigger a resync and collect results.

        Resyncs all kinds from the mapping config.
        """
        if not self._ocean:
            raise RuntimeError("Harness not started. Call start() first.")

        # Clear previously captured entities
        self.port_mock.upserted_entities.clear()
        self.port_mock.deleted_entity_ids.clear()
        self.port_mock.deleted_entities.clear()
        self.port_mock.raw_batches.clear()
        self.port_mock.lifecycle_events.clear()

        try:
            # Call with silent=False so errors are raised and can be captured
            reconciliation_success = await self._ocean.integration.sync_raw_all(
                trigger_type="machine",
                silent=False,
            )
        except ExceptionGroup as e:
            await self._materialize_dsp_entities()
            errors = _flatten_exception_tree(e)
            logger.warning(f"Resync raised ExceptionGroup with {len(errors)} errors")
            return ResyncResult(
                upserted_entities=list(self.port_mock.upserted_entities),
                deleted_entities=list(self.port_mock.deleted_entities),
                errors=errors,
                reconciliation_success=False,
                lifecycle_failures=self._lifecycle_failures(),
            )
        except Exception as e:
            await self._materialize_dsp_entities()
            logger.warning(f"Resync raised an exception: {e}")
            return ResyncResult(
                upserted_entities=list(self.port_mock.upserted_entities),
                deleted_entities=list(self.port_mock.deleted_entities),
                errors=[e],
                reconciliation_success=False,
                lifecycle_failures=self._lifecycle_failures(),
            )

        await self._materialize_dsp_entities()
        return ResyncResult(
            upserted_entities=list(self.port_mock.upserted_entities),
            deleted_entities=list(self.port_mock.deleted_entities),
            errors=self._errors_from_lifecycle_failures(),
            reconciliation_success=reconciliation_success,
            lifecycle_failures=self._lifecycle_failures(),
        )

    def _lifecycle_failures(self) -> list[dict[str, Any]]:
        return [
            event
            for event in self.port_mock.lifecycle_events
            if event.get("status") == "failed"
        ]

    def _errors_from_lifecycle_failures(self) -> list[Exception]:
        """Surface kinds Ocean reported as failed as resync errors.

        Through the DSP a failed kind is reported to the lifecycle API instead of
        raised, so without this a failing resync would look error-free.
        """
        return [
            RuntimeError(f"Lifecycle reported a failure: {event}")
            for event in self._lifecycle_failures()
        ]

    async def _materialize_dsp_entities(self) -> None:
        """Turn raw batches posted to the lakehouse into entities.

        When Ocean processes through the DSP it only posts raw data; the DSP
        applies the mapping and writes the entities. This applies the same
        mapping locally so tests can keep asserting on the resulting entities.
        """
        raw_batches = self.port_mock.raw_batches
        if not raw_batches or not self._ocean:
            return

        integration = self._ocean.integration
        async with event_context(EventType.RESYNC, trigger_type="machine"):
            resources = (
                await integration.port_app_config_handler.get_port_app_config()
            ).resources
            for batch in raw_batches:
                for entry in batch.get("data", []):
                    metadata = entry["metadata"]
                    resource = resources[metadata["resourceIndex"]]
                    result = await integration.entity_processor.parse_items(
                        resource, entry["items"]
                    )
                    entities = [
                        entity.dict(exclude_unset=True, by_alias=True)
                        for entity in result.entity_selector_diff.passed
                    ]
                    if metadata["operation"] == "delete":
                        for entity in entities:
                            self.port_mock.deleted_entity_ids.append(
                                entity["identifier"]
                            )
                            self.port_mock.deleted_entities.append(
                                {
                                    "identifier": entity["identifier"],
                                    "blueprint": entity["blueprint"],
                                }
                            )
                    else:
                        self.port_mock.upserted_entities.extend(entities)

        # The DSP also removes entities that no longer come back from the source.
        upserted = {
            (e.get("blueprint"), e.get("identifier"))
            for e in self.port_mock.upserted_entities
        }
        for existing in self.port_mock.search_entities_response:
            key = (existing.get("blueprint"), existing.get("identifier"))
            if key not in upserted:
                self.port_mock.deleted_entity_ids.append(str(key[1]))
                self.port_mock.deleted_entities.append(
                    {"identifier": key[1], "blueprint": key[0]}
                )

    async def discover_requests(self) -> str:
        """Run a resync with strict=False and print all URLs the integration called.

        Useful when writing tests for a new integration — shows exactly what
        third-party API routes need to be mocked.

        Returns:
            Formatted string listing all discovered requests.
        """
        if not self._ocean:
            raise RuntimeError("Harness not started. Call start() first.")

        try:
            await self._ocean.integration.sync_raw_all(trigger_type="machine")
        except Exception as e:
            logger.warning(f"Discovery resync raised: {e}")

        # Collect all third-party calls (non-Port)
        lines = []
        seen: set[tuple[str, str]] = set()
        for entry in self.third_party_transport.calls:
            method = entry.request.method
            url = str(entry.request.url)
            status = entry.response.status_code
            key = (method, url)
            if key not in seen:
                seen.add(key)
                marker = " ← UNMATCHED (404)" if status == 404 else ""
                lines.append(f"  {method} {url} → {status}{marker}")

        header = f"Discovered {len(lines)} unique third-party requests:"
        output = "\n".join([header] + (lines if lines else ["  (no requests)"]))
        print(output)
        return output

    async def shutdown(self) -> None:
        """Clean up patches and state."""
        # Stop all patches
        for p in self._patches:
            p.stop()
        self._patches.clear()

        # Pop our clients from the LocalStacks
        import port_ocean.utils.async_http as http_module
        import port_ocean.clients.port.utils as port_utils_module

        try:
            http_module._http_client.pop()
        except RuntimeError:
            pass

        try:
            port_utils_module._http_client.pop()
        except RuntimeError:
            pass

        # Reset the Port internal client singleton
        port_utils_module._port_internal_async_client = None  # type: ignore

        # Reset ocean context
        import port_ocean.context.ocean as ocean_ctx_module

        ocean_ctx_module._port_ocean = ocean_ctx_module.PortOceanContext(None)

        # Reset signal handler only if this instance pushed it
        if self._pushed_signal_handler:
            import port_ocean.utils.signal as signal_module

            try:
                signal_module._signal_handler.pop()
            except RuntimeError:
                pass

        # Remove integration path from sys.path only if this instance inserted it
        if self._inserted_sys_path and self.integration_path in sys.path:
            sys.path.remove(self.integration_path)

        self._ocean = None
