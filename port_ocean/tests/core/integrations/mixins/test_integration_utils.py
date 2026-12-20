import hashlib
import json
import asyncio
import socket
import time
from contextlib import asynccontextmanager
from typing import Any
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from port_ocean.context.ocean import PortOceanContext
from port_ocean.core.handlers.entity_processor.jq_entity_processor import (
    JQEntityProcessor,
)
from port_ocean.core.handlers.port_app_config.models import (
    EntityMapping,
    MappingsConfig,
    PortResourceConfig,
    ResourceConfig,
    Selector,
)
from port_ocean.core.models import IntegrationFeatureFlag, ProcessingMode
from port_ocean.core.integrations.mixins.utils import (
    build_lakehouse_data_entry,
    collect_export_env_variables,
    extract_jq_deletion_path_revised,
    handle_items_to_parse,
    is_dsp_mode_enabled,
    is_lakehouse_data_enabled,
    is_live_event_payload_logging_enabled,
    is_redis_live_events_enabled,
    post_live_event_batch_to_lakehouse,
    post_raw_to_lakehouse_and_should_skip_ocean_core,
    probe_dsp_prerequisites,
    warn_if_deprecated_dsp_settings_overridden,
    resync_error_handling,
    resync_function_wrapper,
    resync_generator_wrapper,
    selector_hash_from_selector,
    selector_hash_from_resource,
    selector_query_from_resource,
)
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.core.models import LakehouseEventType, LakehouseOperation


class TestCollectExportEnvVariables:
    def test_returns_none_for_empty_list(self) -> None:
        assert collect_export_env_variables([]) is None

    def test_collects_requested_variables(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FOO", "bar")
        monkeypatch.delenv("MISSING", raising=False)

        assert collect_export_env_variables(["FOO", "MISSING"]) == {
            "FOO": "bar",
            "MISSING": None,
        }


class TestBuildLakehouseDataEntry:
    def test_includes_environment_data_when_configured(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FOO", "bar")

        entry = build_lakehouse_data_entry(
            items=[{"id": "1"}],
            metadata={
                "operation": LakehouseOperation.UPSERT,
                "resource_index": 0,
                "extraction_timestamp": 123,
            },
            export_env_variables=["FOO"],
        )

        assert entry["environment_data"] == {"FOO": "bar"}

    def test_omits_environment_data_when_not_configured(self) -> None:
        entry = build_lakehouse_data_entry(
            items=[{"id": "1"}],
            metadata={
                "operation": LakehouseOperation.UPSERT,
                "resource_index": 0,
                "extraction_timestamp": 123,
            },
            export_env_variables=[],
        )

        assert "environment_data" not in entry


class TestPostLiveEventBatchToLakehouse:
    @staticmethod
    def _entry() -> dict[str, Any]:
        return build_lakehouse_data_entry(
            items=[{"id": "1"}],
            metadata={
                "operation": LakehouseOperation.UPSERT,
                "resource_index": 0,
                "extraction_timestamp": 123,
            },
            export_env_variables=[],
        )

    @pytest.mark.asyncio
    async def test_omitted_event_id_generates_batch_uuid(self) -> None:
        mock_batch = AsyncMock()
        with patch("port_ocean.core.integrations.mixins.utils.ocean") as mock_ocean:
            mock_ocean.port_client.post_integration_raw_data_batch = mock_batch
            await post_live_event_batch_to_lakehouse(
                sync_id="sync-1",
                kind="service",
                data_entries=[self._entry()],
            )

        mock_batch.assert_awaited_once()
        sync_id, batch = mock_batch.call_args[0]
        assert sync_id == "sync-1"
        assert batch["event_type"] == LakehouseEventType.LIVE_EVENT
        assert isinstance(batch["event_id"], str)
        assert batch["event_id"]

    @pytest.mark.asyncio
    async def test_explicit_none_event_id_preserved_on_batch(self) -> None:
        mock_batch = AsyncMock()
        with patch("port_ocean.core.integrations.mixins.utils.ocean") as mock_ocean:
            mock_ocean.port_client.post_integration_raw_data_batch = mock_batch
            await post_live_event_batch_to_lakehouse(
                sync_id="sync-1",
                kind="service",
                data_entries=[self._entry()],
                event_id=None,
            )

        mock_batch.assert_awaited_once()
        _, batch = mock_batch.call_args[0]
        assert batch["event_id"] is None

    @pytest.mark.asyncio
    async def test_explicit_event_id_written_on_batch(self) -> None:
        mock_batch = AsyncMock()
        with patch("port_ocean.core.integrations.mixins.utils.ocean") as mock_ocean:
            mock_ocean.port_client.post_integration_raw_data_batch = mock_batch
            await post_live_event_batch_to_lakehouse(
                sync_id="sync-1",
                kind="service",
                data_entries=[self._entry()],
                event_id="trace-123",
            )

        mock_batch.assert_awaited_once()
        _, batch = mock_batch.call_args[0]
        assert batch["event_id"] == "trace-123"


class TestSelectorHashHelpers:
    def test_selector_query_from_resource_returns_trimmed_query(self) -> None:
        resource = ResourceConfig(
            kind="test-kind",
            selector=Selector(query="  .foo | .bar  "),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )

        assert selector_query_from_resource(resource) == ".foo | .bar"

    def test_selector_query_from_resource_returns_none_for_whitespace(self) -> None:
        resource = ResourceConfig(
            kind="test-kind",
            selector=Selector(query="   "),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )

        assert selector_query_from_resource(resource) is None

    def test_selector_hash_from_query_uses_sha256_hex(self) -> None:
        assert (
            selector_hash_from_selector(".foo")
            == "013b54afaf52ac0983a4ac123b01e809ab7ac8862e67a50f09fcce1293d265c3"
        )

    def test_selector_hash_from_resource_ignores_query_and_hashes_selector(
        self,
    ) -> None:
        resource = ResourceConfig(
            kind="test-kind",
            selector=Selector(query="  .foo  "),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )

        expected_selector_payload = (
            resource.selector.dict(by_alias=True, exclude_none=True, exclude_unset=True)
            if resource.selector
            else {}
        )
        expected_selector_payload.pop("query", None)
        expected_hash = hashlib.sha256(
            json.dumps(
                expected_selector_payload, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        assert selector_hash_from_resource(resource) == expected_hash

    def test_selector_hash_from_resource_is_stable_when_only_query_changes(
        self,
    ) -> None:
        base_resource = ResourceConfig(
            kind="test-kind",
            selector=Selector(query=".foo", exportEnvVariables=["MY_VAR"]),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )
        changed_query_resource = ResourceConfig(
            kind="test-kind",
            selector=Selector(query=".bar", exportEnvVariables=["MY_VAR"]),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )

        assert selector_hash_from_resource(
            base_resource
        ) == selector_hash_from_resource(changed_query_resource)

    def test_selector_hash_from_resource_differs_for_implicit_vs_explicit_defaults(
        self,
    ) -> None:
        implicit_defaults = ResourceConfig(
            kind="test-kind",
            selector=Selector(query=".foo"),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )
        explicit_defaults = ResourceConfig(
            kind="test-kind",
            selector=Selector(query=".foo", exportEnvVariables=[]),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )

        assert selector_hash_from_resource(
            implicit_defaults
        ) != selector_hash_from_resource(explicit_defaults)

    def test_selector_hash_from_resource_returns_none_without_selector(self) -> None:
        resource = ResourceConfig(
            kind="test-kind",
            selector=Selector(query="true"),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )
        resource.selector = None  # type: ignore[assignment]

        assert selector_hash_from_resource(resource) is None

    def test_selector_hash_from_resource_hashes_empty_selector_without_query(
        self,
    ) -> None:
        resource = ResourceConfig(
            kind="test-kind",
            selector=Selector(query=" "),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                )
            ),
        )

        expected_selector_payload = (
            resource.selector.dict(by_alias=True, exclude_none=True, exclude_unset=True)
            if resource.selector
            else {}
        )
        expected_selector_payload.pop("query", None)
        expected_hash = hashlib.sha256(
            json.dumps(
                expected_selector_payload, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        assert selector_hash_from_resource(resource) == expected_hash


class TestExtractJqDeletionPathRevised:
    """Tests for extract_jq_deletion_path_revised function."""

    def test_simple_path(self) -> None:
        """Test extraction of simple path like .key."""
        result = extract_jq_deletion_path_revised(".file.content")
        assert result == ".file.content"

    def test_simple_single_key(self) -> None:
        """Test extraction of single key path."""
        result = extract_jq_deletion_path_revised(".key")
        assert result == ".key"

    def test_nested_path(self) -> None:
        """Test extraction of nested path."""
        result = extract_jq_deletion_path_revised(".file.content.raw")
        assert result == ".file.content.raw"

    def test_path_with_parentheses(self) -> None:
        """Test extraction with surrounding parentheses."""
        result = extract_jq_deletion_path_revised("(.file.content)")
        assert result == ".file.content"

    def test_path_with_pipe_segments(self) -> None:
        """Test extraction from pipe-separated expression."""
        result = extract_jq_deletion_path_revised(". as $all | .file.content")
        assert result == ".file.content"

    def test_path_with_variable_assignment_ignored(self) -> None:
        """Test that variable assignment segments are ignored."""
        result = extract_jq_deletion_path_revised(". as $root | .file.content")
        assert result == ".file.content"

    def test_path_with_variable_access_ignored(self) -> None:
        """Test that variable access like $items is ignored."""
        result = extract_jq_deletion_path_revised("$items | .file.content")
        assert result == ".file.content"

    def test_identity_operator_ignored(self) -> None:
        """Test that identity operator '.' is ignored."""
        result = extract_jq_deletion_path_revised(". | .file.content")
        assert result == ".file.content"

    def test_path_with_fallback_operator(self) -> None:
        """Test path extraction with fallback operator (//)."""
        result = extract_jq_deletion_path_revised(".file.content // {}")
        assert result == ".file.content"

    def test_path_with_fallback_to_null(self) -> None:
        """Test path extraction with fallback to null."""
        result = extract_jq_deletion_path_revised(".file.content // null")
        assert result == ".file.content"

    def test_path_with_fallback_to_empty_array(self) -> None:
        """Test path extraction with fallback to empty array."""
        result = extract_jq_deletion_path_revised(".file.content // []")
        assert result == ".file.content"

    def test_path_with_fallback_to_object(self) -> None:
        """Test path extraction with fallback to object."""
        result = extract_jq_deletion_path_revised(".file.content // {}")
        assert result == ".file.content"

    def test_path_with_bracketed_accessor(self) -> None:
        """Test path extraction with array index accessor."""
        result = extract_jq_deletion_path_revised(".[0].key")
        assert result == ".[0].key"

    def test_path_with_multiple_bracketed_accessors(self) -> None:
        """Test path extraction with multiple array index accessors."""
        result = extract_jq_deletion_path_revised(".[0].[1].key")
        assert result == ".[0].[1].key"

    def test_path_with_mixed_accessors(self) -> None:
        """Test path extraction with mixed key and bracket accessors."""
        result = extract_jq_deletion_path_revised(".file[0].content")
        assert result == ".file[0].content"

    def test_path_with_mixed_accessors_with_dots(self) -> None:
        """Test path extraction with mixed key and bracket accessors with dots."""
        result = extract_jq_deletion_path_revised(".file.[0].content")
        assert result == ".file.[0].content"

    def test_complex_pipe_expression(self) -> None:
        """Test extraction from complex pipe expression."""
        result = extract_jq_deletion_path_revised(
            ". as $all | ($all | .file.content) as $items | $items"
        )
        assert result == ".file.content"

    def test_path_in_parentheses_with_pipes(self) -> None:
        """Test path extraction from parenthesized expression with pipes."""
        result = extract_jq_deletion_path_revised("(. as $all | .file.content)")
        assert result == ".file.content"

    def test_no_path_returns_none(self) -> None:
        """Test that expression without path returns None."""
        result = extract_jq_deletion_path_revised("$items")
        assert result is None

    def test_only_identity_returns_none(self) -> None:
        """Test that expression with only identity operator returns None."""
        result = extract_jq_deletion_path_revised(".")
        assert result is None

    def test_only_variable_returns_none(self) -> None:
        """Test that expression with only variable returns None."""
        result = extract_jq_deletion_path_revised("$items")
        assert result is None

    def test_only_variable_assignment_returns_none(self) -> None:
        """Test that expression with only variable assignment returns None."""
        result = extract_jq_deletion_path_revised(". as $root")
        assert result is None

    def test_malformed_parentheses_returns_none(self) -> None:
        """Test that malformed parentheses return None."""
        result = extract_jq_deletion_path_revised("(.file.content")
        assert result is None

    def test_whitespace_handling(self) -> None:
        """Test that whitespace is properly handled."""
        result = extract_jq_deletion_path_revised("  .file.content  ")
        assert result == ".file.content"

    def test_path_with_underscores(self) -> None:
        """Test path extraction with underscores in keys."""
        result = extract_jq_deletion_path_revised(".file_content.raw_data")
        assert result == ".file_content.raw_data"

    def test_path_with_numbers_in_keys(self) -> None:
        """Test path extraction with numbers in keys."""
        result = extract_jq_deletion_path_revised(".file2.content3")
        assert result == ".file2.content3"

    def test_deeply_nested_path(self) -> None:
        """Test extraction of deeply nested path."""
        result = extract_jq_deletion_path_revised(".a.b.c.d.e.f")
        assert result == ".a.b.c.d.e.f"

    def test_path_with_fallback_in_pipe(self) -> None:
        """Test path extraction with fallback in pipe expression."""
        result = extract_jq_deletion_path_revised(". as $all | .file.content // {}")
        assert result == ".file.content"

    def test_multiple_paths_returns_first(self) -> None:
        """Test that first valid path is returned when multiple exist."""
        result = extract_jq_deletion_path_revised(".first.path | .second.path")
        assert result == ".first.path"

    def test_path_with_complex_bracket_expression(self) -> None:
        """Test path extraction with complex bracket expression."""
        result = extract_jq_deletion_path_revised('.["key"].value')
        assert result == '.["key"].value'

    def test_empty_string_returns_none(self) -> None:
        """Test that empty string returns None."""
        result = extract_jq_deletion_path_revised("")
        assert result is None

    def test_whitespace_only_returns_none(self) -> None:
        """Test that whitespace-only string returns None."""
        result = extract_jq_deletion_path_revised("   ")
        assert result is None

    def test_real_world_file_content_path(self) -> None:
        """Test real-world scenario: file.content path."""
        result = extract_jq_deletion_path_revised(".file.content.raw")
        assert result == ".file.content.raw"

    def test_real_world_with_variable_and_fallback(self) -> None:
        """Test real-world scenario with variable and fallback."""
        result = extract_jq_deletion_path_revised(
            ". as $all | ($all | .file.content.raw) // {}"
        )
        assert result == ".file.content.raw"


class TestHandleItemsToParse:
    """Tests for handle_items_to_parse function with items_to_parse_top_level_transform flag.

    Uses the real JQEntityProcessor with actual jq execution.
    """

    @pytest.fixture
    def resource_config_with_transform(self) -> ResourceConfig:
        """Create a resource config with items_to_parse_top_level_transform=True (default)."""
        return ResourceConfig(
            kind="test-kind",
            selector=Selector(query="true"),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                ),
                itemsToParse=".items",
                itemsToParseName="item",
                itemsToParseTopLevelTransform=True,
            ),
        )

    @pytest.fixture
    def resource_config_no_transform(self) -> ResourceConfig:
        """Create a resource config with items_to_parse_top_level_transform=False."""
        return ResourceConfig(
            kind="test-kind",
            selector=Selector(query="true"),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                ),
                itemsToParse=".items",
                itemsToParseName="item",
                itemsToParseTopLevelTransform=False,
            ),
        )

    @pytest.mark.asyncio
    async def test_items_to_parse_top_level_transform_true_deletes_items_path(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
        resource_config_with_transform: ResourceConfig,
    ) -> None:
        """Test that when items_to_parse_top_level_transform is True, the items path is deleted from the item."""
        raw_data = [
            {
                "id": "1",
                "name": "test-parent",
                "metadata": {"key": "value"},
                "items": [{"sub_id": "a"}, {"sub_id": "b"}],
            }
        ]

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor

            batches: list[list[dict[str, Any]]] = []
            async for batch in handle_items_to_parse(raw_data, "item", ".items", True):
                batches.append(batch)

            assert len(batches) == 1
            assert len(batches[0]) == 2

            # Each merged item should NOT have 'items' key (deleted by jq)
            for merged_item in batches[0]:
                assert "items" not in merged_item
                assert "id" in merged_item
                assert merged_item["id"] == "1"
                assert "name" in merged_item
                assert "metadata" in merged_item
                assert "item" in merged_item

    @pytest.mark.asyncio
    async def test_items_to_parse_top_level_transform_false_preserves_items_path(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
        resource_config_no_transform: ResourceConfig,
    ) -> None:
        """Test that when items_to_parse_top_level_transform is False, the items path is preserved."""
        raw_data = [
            {
                "id": "1",
                "name": "test-parent",
                "metadata": {"key": "value"},
                "items": [{"sub_id": "a"}, {"sub_id": "b"}],
            }
        ]

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor

            batches: list[list[dict[str, Any]]] = []
            async for batch in handle_items_to_parse(raw_data, "item", ".items", False):
                batches.append(batch)

            assert len(batches) == 1
            assert len(batches[0]) == 2

            # Each merged item SHOULD have 'items' key (not deleted)
            for merged_item in batches[0]:
                assert "items" in merged_item
                assert merged_item["items"] == [{"sub_id": "a"}, {"sub_id": "b"}]
                assert "id" in merged_item
                assert "name" in merged_item
                assert "metadata" in merged_item
                assert "item" in merged_item

    @pytest.mark.asyncio
    async def test_items_to_parse_top_level_transform_default_is_true(self) -> None:
        """Test that items_to_parse_top_level_transform defaults to True."""
        resource_config = ResourceConfig(
            kind="test-kind",
            selector=Selector(query="true"),
            port=PortResourceConfig(
                entity=MappingsConfig(
                    mappings=EntityMapping(
                        identifier=".id",
                        title=".name",
                        blueprint='"test"',
                        properties={},
                        relations={},
                    )
                ),
                itemsToParse=".items",
            ),
        )
        assert resource_config.port.items_to_parse_top_level_transform is True

    @pytest.mark.asyncio
    async def test_items_to_parse_with_nested_path_and_transform(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
        resource_config_with_transform: ResourceConfig,
    ) -> None:
        """Test items_to_parse with nested path when transform is True."""
        raw_data = [
            {
                "id": "1",
                "name": "test",
                "data": {"nested": {"items": [{"sub_id": "a"}, {"sub_id": "b"}]}},
            }
        ]

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor

            batches: list[list[dict[str, Any]]] = []
            async for batch in handle_items_to_parse(
                raw_data, "item", ".data.nested.items", True
            ):
                batches.append(batch)

            assert len(batches) == 1
            assert len(batches[0]) == 2

            # Verify the nested path was deleted
            for merged_item in batches[0]:
                assert "item" in merged_item
                assert merged_item["id"] == "1"
                # The nested items should be deleted
                assert (
                    merged_item.get("data", {}).get("nested", {}).get("items") is None
                )

    @pytest.mark.asyncio
    async def test_items_to_parse_with_multiple_parents(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
        resource_config_with_transform: ResourceConfig,
    ) -> None:
        """Test handling multiple parent items with items_to_parse_top_level_transform."""
        raw_data = [
            {"id": "1", "items": [{"sub_id": "a"}]},
            {"id": "2", "items": [{"sub_id": "b"}, {"sub_id": "c"}]},
        ]

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor

            all_items: list[dict[str, Any]] = []
            async for batch in handle_items_to_parse(raw_data, "item", ".items", True):
                all_items.extend(batch)

            assert len(all_items) == 3
            # Verify parent data is correctly associated
            assert all_items[0]["id"] == "1"
            assert all_items[0]["item"]["sub_id"] == "a"
            assert all_items[1]["id"] == "2"
            assert all_items[1]["item"]["sub_id"] == "b"
            assert all_items[2]["id"] == "2"
            assert all_items[2]["item"]["sub_id"] == "c"

    @pytest.mark.asyncio
    async def test_items_to_parse_skips_non_list_data(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
        resource_config_with_transform: ResourceConfig,
    ) -> None:
        """Test that non-list items_to_parse data is skipped with a warning."""
        raw_data = [
            {"id": "1", "items": "not-a-list"},
        ]

        with (
            patch(
                "port_ocean.core.integrations.mixins.utils.ocean"
            ) as mock_ocean_context,
            patch("port_ocean.core.integrations.mixins.utils.logger") as mock_logger,
        ):
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor

            batches: list[list[dict[str, Any]]] = []
            async for batch in handle_items_to_parse(raw_data, "item", ".items", True):
                batches.append(batch)

            # Should have no batches since item was skipped
            assert len(batches) == 0
            # Warning should have been logged
            mock_logger.warning.assert_called_once()
            assert "Expected list" in mock_logger.warning.call_args[0][0]

    @pytest.mark.asyncio
    async def test_items_to_parse_verifies_actual_jq_deletion(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
        resource_config_with_transform: ResourceConfig,
    ) -> None:
        """Test that the actual jq del() expression works correctly."""
        raw_data = [
            {
                "id": "1",
                "keep_this": "should stay",
                "items": [{"sub_id": "a"}],
                "also_keep": 123,
            }
        ]

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor

            batches: list[list[dict[str, Any]]] = []
            async for batch in handle_items_to_parse(raw_data, "item", ".items", True):
                batches.append(batch)

            assert len(batches) == 1
            merged_item = batches[0][0]

            # Verify items was deleted but other fields remain
            assert "items" not in merged_item
            assert merged_item["id"] == "1"
            assert merged_item["keep_this"] == "should stay"
            assert merged_item["also_keep"] == 123
            assert merged_item["item"] == {"sub_id": "a"}

    @pytest.mark.asyncio
    async def test_items_to_parse_no_transform_preserves_all_fields(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
        resource_config_no_transform: ResourceConfig,
    ) -> None:
        """Test that with transform=False, all original fields are preserved including items."""
        raw_data = [
            {
                "id": "1",
                "keep_this": "should stay",
                "items": [{"sub_id": "a"}],
                "also_keep": 123,
            }
        ]

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor

            batches: list[list[dict[str, Any]]] = []
            async for batch in handle_items_to_parse(raw_data, "item", ".items", False):
                batches.append(batch)

            assert len(batches) == 1
            merged_item = batches[0][0]

            # Verify all fields remain including items
            assert merged_item["items"] == [{"sub_id": "a"}]
            assert merged_item["id"] == "1"
            assert merged_item["keep_this"] == "should stay"
            assert merged_item["also_keep"] == 123
            assert merged_item["item"] == {"sub_id": "a"}


@pytest.mark.usefixtures("legacy_processing_path")
class TestResyncGeneratorWrapperDoesNotMutateYieldedBatches:
    """Regression test: resync_generator_wrapper must not mutate the lists
    yielded by integration generators.

    When itemsToParse is enabled, handle_items_to_parse iterates over the
    result list. The original list reference from the integration's generator
    must remain intact so the generator can still inspect it (e.g. read
    len(items) for pagination decisions) after yielding.
    """

    @pytest.mark.asyncio
    async def test_items_to_parse_does_not_mutate_original_list(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
    ) -> None:
        """Verify that the list yielded by the integration generator is not
        mutated after handle_items_to_parse processes it."""
        # The list that the integration generator yields
        original_batch = [
            {"id": "1", "items": [{"sub_id": "a"}]},
            {"id": "2", "items": [{"sub_id": "b"}]},
        ]
        original_length = len(original_batch)

        async def fake_generator(kind: str) -> Any:
            yield original_batch

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor
            mock_ocean_context.metrics = mock_context.app.metrics

            async for _batch in resync_generator_wrapper(
                fake_generator,
                "test-kind",
                items_to_parse_name="item",
                items_to_parse=".items",
            ):
                pass

            # The original list must NOT have been mutated
            assert len(original_batch) == original_length

    @pytest.mark.asyncio
    async def test_items_to_parse_sends_examples_before_expansion(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
    ) -> None:
        original_batch = [
            {
                "id": "1",
                "keep_this": "should stay",
                "items": [{"sub_id": "a"}, {"sub_id": "b"}],
            }
        ]

        async def fake_generator(kind: str) -> Any:
            yield original_batch

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor
            mock_ocean_context.metrics = mock_context.app.metrics
            mock_ocean_context.port_client.ingest_integration_kind_examples = (
                AsyncMock()
            )

            expanded_batches = [
                batch
                async for batch in resync_generator_wrapper(
                    fake_generator,
                    "test-kind",
                    items_to_parse_name="item",
                    items_to_parse=".items",
                    send_raw_data_examples_amount=1,
                )
            ]

            mock_ocean_context.port_client.ingest_integration_kind_examples.assert_awaited_once_with(
                "test-kind",
                [
                    {
                        "id": "1",
                        "keep_this": "should stay",
                        "items": [{"sub_id": "a"}, {"sub_id": "b"}],
                    }
                ],
                should_log=False,
            )
            assert expanded_batches == [
                [
                    {"id": "1", "keep_this": "should stay", "item": {"sub_id": "a"}},
                    {"id": "1", "keep_this": "should stay", "item": {"sub_id": "b"}},
                ]
            ]

    @pytest.mark.asyncio
    async def test_resync_function_wrapper_sends_examples_before_parsing(
        self,
    ) -> None:
        raw_results = [{"id": "1"}, {"id": "2"}]

        async def fake_resync(kind: str) -> list[dict[str, Any]]:
            return raw_results

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.port_client.ingest_integration_kind_examples = (
                AsyncMock()
            )

            result = await resync_function_wrapper(
                fake_resync,
                "test-kind",
                send_raw_data_examples_amount=1,
            )

            assert result == raw_results
            mock_ocean_context.port_client.ingest_integration_kind_examples.assert_awaited_once_with(
                "test-kind", [{"id": "1"}], should_log=False
            )

    @pytest.mark.asyncio
    async def test_resync_generator_wrapper_sends_examples_without_items_to_parse(
        self,
    ) -> None:
        raw_results = [{"id": "1"}, {"id": "2"}]

        async def fake_generator(kind: str) -> Any:
            yield raw_results

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.port_client.ingest_integration_kind_examples = (
                AsyncMock()
            )

            batches = [
                batch
                async for batch in resync_generator_wrapper(
                    fake_generator,
                    "test-kind",
                    items_to_parse_name="item",
                    send_raw_data_examples_amount=1,
                )
            ]

            assert batches == [raw_results]
            mock_ocean_context.port_client.ingest_integration_kind_examples.assert_awaited_once_with(
                "test-kind", [{"id": "1"}], should_log=False
            )

    @pytest.mark.asyncio
    async def test_items_to_parse_retries_examples_on_later_batch_after_failure(
        self,
        mock_context: PortOceanContext,
        mock_entity_processor: JQEntityProcessor,
    ) -> None:
        first_batch = [{"id": "1", "items": [{"sub_id": "a"}]}]
        second_batch = [{"id": "2", "items": [{"sub_id": "b"}]}]

        async def fake_generator(kind: str) -> Any:
            yield first_batch
            yield second_batch

        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.yield_items_to_parse_batch_size = 100
            mock_ocean_context.app.integration.entity_processor = mock_entity_processor
            mock_ocean_context.metrics = mock_context.app.metrics
            mock_ocean_context.port_client.ingest_integration_kind_examples = AsyncMock(
                side_effect=[Exception("temporary failure"), None]
            )

            _expanded_batches = [
                batch
                async for batch in resync_generator_wrapper(
                    fake_generator,
                    "test-kind",
                    items_to_parse_name="item",
                    items_to_parse=".items",
                    send_raw_data_examples_amount=1,
                )
            ]

            assert (
                mock_ocean_context.port_client.ingest_integration_kind_examples.await_count
                == 2
            )
            calls = (
                mock_ocean_context.port_client.ingest_integration_kind_examples.await_args_list
            )
            assert calls[0].args == (
                "test-kind",
                [{"id": "1", "items": [{"sub_id": "a"}]}],
            )
            assert calls[0].kwargs == {"should_log": False}
            assert calls[1].args == (
                "test-kind",
                [{"id": "2", "items": [{"sub_id": "b"}]}],
            )
            assert calls[1].kwargs == {"should_log": False}


def _configure_probe(
    mock_ocean_context: MagicMock,
    flags: list[str] | None = None,
    ingest_url: str = "https://ingest.example.test",
) -> None:
    mock_ocean_context.port_client.get_organization_feature_flags = AsyncMock(
        return_value=(
            [
                IntegrationFeatureFlag.LAKEHOUSE_ELIGIBLE,
                IntegrationFeatureFlag.DATA_SOURCE_PROCESSOR_ENABLED,
            ]
            if flags is None
            else flags
        )
    )
    mock_ocean_context.port_client.get_ingest_attributes = AsyncMock(
        return_value={"ingestUrl": ingest_url}
    )
    mock_ocean_context.port_client.auth.headers = AsyncMock(
        return_value={"Authorization": "Bearer test-token"}
    )


class TestProcessingModes:
    @pytest.fixture(autouse=True)
    def probe_get(self) -> Any:
        """Stub the probe's own (non-retrying) HTTP client."""
        get = AsyncMock(return_value=httpx.Response(200))
        with (
            patch(
                "port_ocean.core.integrations.mixins.utils.httpx.AsyncClient"
            ) as client_cls,
            patch(
                "port_ocean.core.integrations.mixins.utils.resolve_verify_param",
                return_value=True,
            ),
        ):
            client_cls.return_value.__aenter__.return_value.get = get
            yield get

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "mode,lakehouse_enabled,flags",
        [
            (
                ProcessingMode.ocean_core,
                True,
                [IntegrationFeatureFlag.LAKEHOUSE_ELIGIBLE],
            ),
            (ProcessingMode.dsp, False, []),
            (ProcessingMode.dsp, True, []),
            (ProcessingMode.ocean_core, False, []),
        ],
    )
    async def test_dsp_path_is_used_regardless_of_settings_and_flags(
        self,
        mode: ProcessingMode,
        lakehouse_enabled: bool,
        flags: list[str],
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.processing_mode = mode
            mock_ocean_context.config.lakehouse_enabled = lakehouse_enabled
            mock_ocean_context.port_client.get_organization_feature_flags = AsyncMock(
                return_value=flags
            )

            assert await is_dsp_mode_enabled() is True
            assert await is_lakehouse_data_enabled() is True

    @pytest.mark.asyncio
    async def test_dsp_path_is_used_when_flag_fetch_raises(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.port_client.get_organization_feature_flags = AsyncMock(
                side_effect=Exception("timeout")
            )

            assert await is_dsp_mode_enabled() is True
            assert await is_lakehouse_data_enabled() is True

    @pytest.mark.asyncio
    async def test_raw_post_goes_to_lakehouse_fatally_when_flags_unavailable(
        self,
    ) -> None:
        with (
            patch(
                "port_ocean.core.integrations.mixins.utils.ocean"
            ) as mock_ocean_context,
            patch(
                "port_ocean.core.integrations.mixins.utils.post_raw_kind_to_lakehouse",
                new_callable=AsyncMock,
            ) as mock_post,
        ):
            mock_ocean_context.config.processing_mode = ProcessingMode.ocean_core
            mock_ocean_context.config.lakehouse_enabled = False
            mock_ocean_context.port_client.get_organization_feature_flags = AsyncMock(
                side_effect=Exception("timeout")
            )

            skipped = await post_raw_to_lakehouse_and_should_skip_ocean_core(
                "kind", [{"id": "1"}], LakehouseOperation.UPSERT, [(0, MagicMock())]
            )

        assert skipped is True
        mock_post.assert_awaited_once()
        assert mock_post.call_args.kwargs["fatal"] is True

    def test_deprecated_settings_warning_emitted_when_overridden(self) -> None:
        config = MagicMock()
        config.processing_mode = ProcessingMode.ocean_core
        config.lakehouse_enabled = False
        with patch("port_ocean.core.integrations.mixins.utils.logger") as mock_logger:
            warn_if_deprecated_dsp_settings_overridden(config)

        mock_logger.warning.assert_called_once()
        message = mock_logger.warning.call_args.args[0]
        assert "processing_mode" in message and "lakehouse_enabled" in message
        assert "ignored" in message

    def test_deprecated_settings_warning_not_emitted_for_defaults(self) -> None:
        config = MagicMock()
        config.processing_mode = ProcessingMode.dsp
        config.lakehouse_enabled = True
        with patch("port_ocean.core.integrations.mixins.utils.logger") as mock_logger:
            warn_if_deprecated_dsp_settings_overridden(config)

        mock_logger.warning.assert_not_called()

    @pytest.mark.asyncio
    async def test_startup_probe_is_silent_when_everything_is_reachable(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            _configure_probe(mock_ocean_context)
            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                await probe_dsp_prerequisites()

        mock_logger.error.assert_not_called()

    @pytest.mark.asyncio
    async def test_startup_probe_logs_error_for_missing_flags(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            _configure_probe(mock_ocean_context, flags=[])
            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                await probe_dsp_prerequisites()

        mock_logger.bind.assert_not_called()
        mock_logger.error.assert_called_once()
        assert "feature flags" in mock_logger.error.call_args.args[0]

    @pytest.mark.asyncio
    async def test_startup_probe_logs_error_when_flag_read_fails(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            _configure_probe(mock_ocean_context)
            mock_ocean_context.port_client.get_organization_feature_flags = AsyncMock(
                side_effect=Exception("boom")
            )
            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                await probe_dsp_prerequisites()

        mock_logger.error.assert_called_once()
        assert "feature flags" in mock_logger.error.call_args.args[0]

    @pytest.mark.asyncio
    async def test_startup_probe_logs_error_on_dns_failure(
        self, probe_get: AsyncMock
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            _configure_probe(mock_ocean_context)
            probe_get.side_effect = httpx.ConnectError("Name or service not known")
            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                await probe_dsp_prerequisites()

        mock_logger.error.assert_called_once()
        assert "DNS" in mock_logger.error.call_args.args[0]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status_code", [404, 405])
    async def test_startup_probe_ignores_method_or_path_not_allowed(
        self, status_code: int, probe_get: AsyncMock
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            _configure_probe(mock_ocean_context)
            probe_get.return_value = httpx.Response(status_code)
            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                await probe_dsp_prerequisites()

        mock_logger.error.assert_not_called()

    @pytest.mark.asyncio
    async def test_startup_probe_logs_error_on_http_server_error(
        self, probe_get: AsyncMock
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            _configure_probe(mock_ocean_context)
            probe_get.return_value = httpx.Response(503)
            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                await probe_dsp_prerequisites()

        mock_logger.error.assert_called_once()
        assert "503" in mock_logger.error.call_args.args[0]

    @pytest.mark.asyncio
    async def test_startup_probe_logs_error_on_http_client_error(
        self, probe_get: AsyncMock
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            _configure_probe(mock_ocean_context)
            probe_get.return_value = httpx.Response(403)
            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                await probe_dsp_prerequisites()

        mock_logger.bind.assert_not_called()
        mock_logger.error.assert_called_once()
        assert "403" in mock_logger.error.call_args.args[0]

    @pytest.mark.asyncio
    async def test_startup_probe_is_bounded_and_logs_error_on_timeout(
        self, probe_get: AsyncMock
    ) -> None:
        async def hang(*_: Any, **__: Any) -> None:
            await asyncio.sleep(60)

        with (
            patch(
                "port_ocean.core.integrations.mixins.utils.ocean"
            ) as mock_ocean_context,
            patch(
                "port_ocean.core.integrations.mixins.utils.DSP_PROBE_TIMEOUT_SECONDS",
                0.05,
            ),
        ):
            _configure_probe(mock_ocean_context)
            probe_get.side_effect = hang
            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                await asyncio.wait_for(probe_dsp_prerequisites(), timeout=5)

        mock_logger.bind.assert_not_called()
        mock_logger.error.assert_called()
        assert "timed out" in mock_logger.error.call_args.args[0]

    @pytest.mark.asyncio
    async def test_is_live_event_payload_logging_config_off_skips_feature_flags(
        self,
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.live_events.payload_logging_enabled = False
            mock_ocean_context.port_client.get_organization_feature_flags = AsyncMock(
                return_value=[
                    IntegrationFeatureFlag.LIVE_EVENTS_PAYLOAD_LOGGING_ENABLED
                ]
            )

            result = await is_live_event_payload_logging_enabled()

        assert result is False
        mock_ocean_context.port_client.get_organization_feature_flags.assert_not_called()

    @pytest.mark.asyncio
    async def test_is_live_event_payload_logging_config_on_feature_flag_off(
        self,
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.live_events.payload_logging_enabled = True
            mock_ocean_context.port_client.get_organization_feature_flags = AsyncMock(
                return_value=[]
            )

            result = await is_live_event_payload_logging_enabled()

        assert result is False
        mock_ocean_context.port_client.get_organization_feature_flags.assert_called_once()

    @pytest.mark.asyncio
    async def test_is_live_event_payload_logging_enabled_when_both_gates_on(
        self,
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.live_events.payload_logging_enabled = True
            mock_ocean_context.port_client.get_organization_feature_flags = AsyncMock(
                return_value=[
                    IntegrationFeatureFlag.LIVE_EVENTS_PAYLOAD_LOGGING_ENABLED
                ]
            )

            result = await is_live_event_payload_logging_enabled()

        assert result is True
        mock_ocean_context.port_client.get_organization_feature_flags.assert_called_once()

    @pytest.mark.asyncio
    async def test_is_redis_live_events_enabled_when_org_not_blocked(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.live_events.is_redis_stream_consumer_enabled = (
                True
            )
            mock_ocean_context.port_client.is_organization_blocked = AsyncMock(
                return_value=False
            )

            result = await is_redis_live_events_enabled()

        assert result is True
        mock_ocean_context.port_client.is_organization_blocked.assert_called_once()

    @pytest.mark.asyncio
    async def test_is_redis_live_events_disabled_when_env_opt_in_off(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.live_events.is_redis_stream_consumer_enabled = (
                False
            )
            mock_ocean_context.port_client.is_organization_blocked = AsyncMock(
                return_value=False
            )

            result = await is_redis_live_events_enabled()

        assert result is False
        mock_ocean_context.port_client.is_organization_blocked.assert_not_called()

    @pytest.mark.asyncio
    async def test_is_redis_live_events_disabled_when_org_blocked(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.live_events.is_redis_stream_consumer_enabled = (
                True
            )
            mock_ocean_context.port_client.is_organization_blocked = AsyncMock(
                return_value=True
            )

            result = await is_redis_live_events_enabled()

        assert result is False
        mock_ocean_context.port_client.is_organization_blocked.assert_called_once()

    @pytest.mark.asyncio
    async def test_is_redis_live_events_enabled_uses_local_only_warning_on_exception(
        self,
    ) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.ocean"
        ) as mock_ocean_context:
            mock_ocean_context.config.live_events.is_redis_stream_consumer_enabled = (
                True
            )
            mock_ocean_context.port_client.is_organization_blocked = AsyncMock(
                side_effect=Exception("timeout")
            )

            with patch(
                "port_ocean.core.integrations.mixins.utils.logger"
            ) as mock_logger:
                mock_bound = mock_logger.bind.return_value
                result = await is_redis_live_events_enabled()

        assert result is False
        mock_logger.bind.assert_called_with(local_only=True)
        mock_bound.warning.assert_called_once()
        assert "Failed to check Redis live events settings" in (
            mock_bound.warning.call_args.args[0]
        )


class TestStartupProbeRealClient:
    """Run the probe through a real HTTP client against local sockets.

    The probe must not go through the retrying Port client: its backoff outlasts
    the probe bound and would hide the cause behind the generic timeout message.
    """

    @staticmethod
    @asynccontextmanager
    async def _serve(status_code: int) -> AsyncIterator[tuple[str, list[str]]]:
        requests: list[str] = []

        async def handle(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            head = await reader.readuntil(b"\r\n\r\n")
            requests.append(head.decode())
            writer.write(
                f"HTTP/1.1 {status_code} X\r\nContent-Length: 0\r\n"
                "Connection: close\r\n\r\n".encode()
            )
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            yield f"http://127.0.0.1:{port}/ingest", requests
        finally:
            server.close()
            await server.wait_closed()

    async def _run_probe(self, ingest_url: str) -> MagicMock:
        with (
            patch(
                "port_ocean.core.integrations.mixins.utils.ocean"
            ) as mock_ocean_context,
            patch(
                "port_ocean.core.integrations.mixins.utils.resolve_verify_param",
                return_value=True,
            ),
            patch("port_ocean.core.integrations.mixins.utils.logger") as mock_logger,
        ):
            _configure_probe(mock_ocean_context, ingest_url=ingest_url)
            await asyncio.wait_for(probe_dsp_prerequisites(), timeout=4)
        return mock_logger

    @pytest.mark.asyncio
    async def test_connection_refused_logs_unreachable_not_timeout(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        started = time.monotonic()
        mock_logger = await self._run_probe(f"http://127.0.0.1:{port}/ingest")

        assert time.monotonic() - started < 2
        mock_logger.error.assert_called_once()
        message = mock_logger.error.call_args.args[0]
        assert "unreachable" in message
        assert "timed out" not in message

    @pytest.mark.asyncio
    async def test_server_error_is_reported_after_a_single_request(self) -> None:
        async with self._serve(503) as (url, requests):
            mock_logger = await self._run_probe(url)

        assert len(requests) == 1
        mock_logger.error.assert_called_once()
        message = mock_logger.error.call_args.args[0]
        assert "503" in message
        assert "timed out" not in message

    @pytest.mark.asyncio
    async def test_probe_request_carries_the_delivery_auth_headers(self) -> None:
        async with self._serve(200) as (url, requests):
            mock_logger = await self._run_probe(url)

        assert len(requests) == 1
        assert "authorization: bearer test-token" in requests[0].lower()
        mock_logger.error.assert_not_called()

    @pytest.mark.asyncio
    async def test_not_found_is_treated_as_reachable(self) -> None:
        async with self._serve(404) as (url, requests):
            mock_logger = await self._run_probe(url)

        assert len(requests) == 1
        mock_logger.error.assert_not_called()


class TestResyncErrorHandling:
    def test_ocean_abort_re_raised_without_logging(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.logger.exception"
        ) as mock_exception:
            with pytest.raises(OceanAbortException, match="tree fetch failed"):
                with resync_error_handling():
                    raise OceanAbortException("tree fetch failed")

            mock_exception.assert_not_called()

    def test_unexpected_exception_is_logged_and_wrapped(self) -> None:
        with patch(
            "port_ocean.core.integrations.mixins.utils.logger.exception"
        ) as mock_exception:
            with pytest.raises(OceanAbortException, match="Failed to execute resync"):
                with resync_error_handling():
                    raise ValueError("unexpected")

            mock_exception.assert_called_once()

    def test_exception_group_is_logged_and_wrapped(self) -> None:
        abort = OceanAbortException("tree fetch failed")
        group = ExceptionGroup("file failed with 1 error(s)", [abort])
        with patch(
            "port_ocean.core.integrations.mixins.utils.logger.exception"
        ) as mock_exception:
            with pytest.raises(OceanAbortException, match="Failed to execute resync"):
                with resync_error_handling():
                    raise group

            mock_exception.assert_called_once()


@pytest.mark.asyncio
async def test_live_event_batch_failure_is_logged_at_error_level() -> None:
    entry = build_lakehouse_data_entry(
        items=[{"id": "1"}],
        metadata={
            "operation": LakehouseOperation.UPSERT,
            "resource_index": 0,
            "extraction_timestamp": 1,
        },
        export_env_variables=[],
    )
    with (
        patch("port_ocean.core.integrations.mixins.utils.ocean") as mock_ocean_context,
        patch("port_ocean.core.integrations.mixins.utils.logger") as mock_logger,
    ):
        mock_ocean_context.port_client.post_integration_raw_data_batch = AsyncMock(
            side_effect=Exception("boom")
        )
        sent = await post_live_event_batch_to_lakehouse(
            sync_id="sync", kind="kind", data_entries=[entry]
        )

    assert sent is False
    mock_logger.error.assert_called_once()
    mock_logger.bind.assert_not_called()
