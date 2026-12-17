from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from port_ocean.integration_testing.harness import IntegrationTestHarness


def _harness(
    search: list[dict[str, Any]] | None = None, mapping: dict[str, Any] | None = None
) -> IntegrationTestHarness:
    harness = IntegrationTestHarness(
        integration_path=".",
        port_mapping_config=mapping or {"resources": []},
        third_party_transport=MagicMock(),
        port_search_entities_response=search,
    )
    harness._ocean = MagicMock()
    return harness


def _entity(identifier: Any, blueprint: str = "bp") -> dict[str, Any]:
    return {"identifier": identifier, "blueprint": blueprint}


def _mark_dsp(harness: IntegrationTestHarness) -> None:
    harness.port_mock.lifecycle_events.append({"status": "started"})


def test_deletes_entities_missing_after_a_clean_resync() -> None:
    harness = _harness(search=[_entity("a"), _entity("b"), _entity("c")])
    harness.port_mock.upserted_entities.extend([_entity("a"), _entity("b")])

    harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == [_entity("c")]


def test_skips_deletes_when_an_upserted_identifier_is_a_search_query() -> None:
    harness = _harness(search=[_entity("a"), _entity("b")])
    harness.port_mock.upserted_entities.append(_entity({"combinator": "and"}))

    harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == []


def test_skips_deletes_for_blueprints_with_delete_disabled() -> None:
    harness = _harness(search=[_entity("a"), _entity("b", "kept")])
    harness._delete_disabled_blueprints.add("kept")

    harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == [_entity("a")]


def test_skips_deletes_above_the_deletion_threshold() -> None:
    harness = _harness(
        search=[_entity("a"), _entity("b"), _entity("c")],
        mapping={"resources": [], "entityDeletionThreshold": 0.5},
    )
    harness.port_mock.upserted_entities.append(_entity("a"))

    harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == []


@pytest.mark.asyncio
async def test_nothing_is_materialized_when_the_resync_did_not_run_through_the_dsp() -> (
    None
):
    harness = _harness()
    harness.port_mock.raw_batches.append(
        {"data": [{"items": [{}], "metadata": {"resourceIndex": 0}}]}
    )

    assert await harness._materialize_dsp_entities() == []
    assert harness.port_mock.upserted_entities == []


def _resource(resource_id: str | None, items_to_parse: str | None = None) -> Any:
    return SimpleNamespace(
        resource_id=resource_id,
        enable_delete=True,
        port=SimpleNamespace(
            items_to_parse=items_to_parse,
            items_to_parse_name="item",
            items_to_parse_top_level_transform=True,
        ),
    )


def _wire(harness: IntegrationTestHarness, resources: list[Any]) -> AsyncMock:
    parse_items = AsyncMock(
        return_value=SimpleNamespace(
            errors=[], entity_selector_diff=SimpleNamespace(passed=[])
        )
    )
    integration = harness._ocean.integration  # type: ignore[union-attr]
    integration.port_app_config_handler.get_port_app_config = AsyncMock(
        return_value=SimpleNamespace(resources=resources)
    )
    integration.entity_processor.parse_items = parse_items
    return parse_items


@pytest.mark.asyncio
async def test_a_grouped_entry_is_mapped_through_every_block_of_the_resource() -> None:
    harness = _harness()
    _mark_dsp(harness)
    resources = [_resource("shared"), _resource("shared"), _resource(None)]
    parse_items = _wire(harness, resources)
    harness.port_mock.raw_batches.append(
        {
            "data": [
                {
                    "items": [{"id": 1}],
                    "metadata": {
                        "resourceIndex": 0,
                        "resourceId": "shared",
                        "operation": "upsert",
                    },
                }
            ]
        }
    )

    await harness._materialize_dsp_entities()

    assert [call.args[0] for call in parse_items.await_args_list] == resources[:2]


@pytest.mark.asyncio
async def test_items_to_parse_pages_are_expanded_before_mapping() -> None:
    harness = _harness()
    _mark_dsp(harness)
    parse_items = _wire(harness, [_resource(None, items_to_parse=".children")])
    harness.port_mock.raw_batches.append(
        {
            "data": [
                {
                    "items": [{"children": [1, 2]}],
                    "metadata": {"resourceIndex": 0, "operation": "upsert"},
                }
            ]
        }
    )

    async def expand(*_: Any, **__: Any) -> Any:
        yield [{"item": 1}, {"item": 2}]

    with patch("port_ocean.integration_testing.harness.handle_items_to_parse", expand):
        await harness._materialize_dsp_entities()

    assert parse_items.await_args.args[1] == [{"item": 1}, {"item": 2}]


@pytest.mark.asyncio
async def test_mapping_errors_are_returned() -> None:
    harness = _harness()
    _mark_dsp(harness)
    parse_items = _wire(harness, [_resource(None)])
    boom = ValueError("bad mapping")
    parse_items.return_value = SimpleNamespace(
        errors=[boom], entity_selector_diff=SimpleNamespace(passed=[])
    )
    harness.port_mock.raw_batches.append(
        {
            "data": [
                {
                    "items": [{}],
                    "metadata": {"resourceIndex": 0, "operation": "upsert"},
                }
            ]
        }
    )

    assert await harness._materialize_dsp_entities() == [boom]
