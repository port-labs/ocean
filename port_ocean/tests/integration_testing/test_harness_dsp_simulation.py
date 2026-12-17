from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from port_ocean.integration_testing.harness import IntegrationTestHarness


def _resource(
    resource_id: str | None = None,
    items_to_parse: str | None = None,
    enable_delete: bool = True,
    blueprint: str = '"bp"',
) -> Any:
    return SimpleNamespace(
        resource_id=resource_id,
        enable_delete=enable_delete,
        port=SimpleNamespace(
            items_to_parse=items_to_parse,
            items_to_parse_name="item",
            items_to_parse_top_level_transform=True,
            entity=SimpleNamespace(mappings=SimpleNamespace(blueprint=blueprint)),
        ),
    )


def _harness(
    search: list[dict[str, Any]] | None = None,
    mapping: dict[str, Any] | None = None,
    resources: list[Any] | None = None,
) -> tuple[IntegrationTestHarness, AsyncMock]:
    harness = IntegrationTestHarness(
        integration_path=".",
        port_mapping_config=mapping or {"resources": []},
        third_party_transport=MagicMock(),
        port_search_entities_response=search,
    )
    ocean: Any = MagicMock()
    parse_items = AsyncMock(
        return_value=SimpleNamespace(
            errors=[], entity_selector_diff=SimpleNamespace(passed=[])
        )
    )
    ocean.integration.port_app_config_handler.get_port_app_config = AsyncMock(
        return_value=SimpleNamespace(resources=resources or [_resource()])
    )
    ocean.integration.entity_processor.parse_items = parse_items
    harness._ocean = ocean
    return harness, parse_items


def _entity(
    identifier: Any, blueprint: str = "bp", relations: dict[str, Any] | None = None
) -> dict[str, Any]:
    entity: dict[str, Any] = {"identifier": identifier, "blueprint": blueprint}
    if relations is not None:
        entity["relations"] = relations
    return entity


def _mark_dsp(harness: IntegrationTestHarness) -> None:
    harness.port_mock.lifecycle_events.append({"status": "started"})


def _raw(harness: IntegrationTestHarness, items: list[Any], **metadata: Any) -> None:
    harness.port_mock.raw_batches.append(
        {
            "data": [
                {
                    "items": items,
                    "metadata": {"resourceIndex": 0, "operation": "upsert", **metadata},
                }
            ]
        }
    )


@pytest.mark.asyncio
async def test_deletes_entities_missing_after_a_clean_resync() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b"), _entity("c")])
    harness.port_mock.upserted_entities.extend([_entity("a"), _entity("b")])

    await harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == [_entity("c")]


@pytest.mark.asyncio
async def test_skips_deletes_when_an_upserted_identifier_is_a_search_query() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b")])
    harness.port_mock.upserted_entities.append(_entity({"combinator": "and"}))

    await harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == []


@pytest.mark.asyncio
async def test_skips_deletes_when_a_relation_is_a_search_query() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b")])
    harness.port_mock.upserted_entities.append(
        _entity("c", relations={"owner": {"combinator": "and"}})
    )

    await harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == []


@pytest.mark.asyncio
async def test_keeps_entities_that_kept_entities_relate_to() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("owner"), _entity("stale")])
    harness.port_mock.upserted_entities.append(
        _entity("a", relations={"owner": "owner"})
    )

    await harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == [_entity("stale")]


@pytest.mark.asyncio
async def test_deletes_related_entities_when_missing_related_creation_is_off() -> None:
    harness, _ = _harness(
        search=[_entity("a"), _entity("owner")],
        mapping={"resources": [], "createMissingRelatedEntities": False},
    )
    harness.port_mock.upserted_entities.append(
        _entity("a", relations={"owner": "owner"})
    )

    await harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == [_entity("owner")]


@pytest.mark.asyncio
async def test_a_delete_disabled_resource_protects_its_blueprint_without_output() -> (
    None
):
    harness, _ = _harness(
        search=[_entity("a"), _entity("b", "kept")],
        resources=[_resource(enable_delete=False, blueprint='"kept"'), _resource()],
    )

    await harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == [_entity("a")]


@pytest.mark.asyncio
async def test_skips_deletes_when_a_delete_disabled_blueprint_is_dynamic() -> None:
    harness, _ = _harness(
        search=[_entity("a"), _entity("b")],
        resources=[_resource(enable_delete=False, blueprint=".kind")],
    )

    await harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == []


@pytest.mark.asyncio
async def test_skips_deletes_above_the_deletion_threshold() -> None:
    harness, _ = _harness(
        search=[_entity("a"), _entity("b"), _entity("c")],
        mapping={"resources": [], "entityDeletionThreshold": 0.5},
    )
    harness.port_mock.upserted_entities.append(_entity("a"))

    await harness._simulate_dsp_deletions()

    assert harness.port_mock.deleted_entities == []


@pytest.mark.asyncio
async def test_nothing_is_materialized_when_the_resync_did_not_run_through_the_dsp() -> (
    None
):
    harness, _ = _harness()
    _raw(harness, [{}])

    assert await harness._materialize_dsp_entities() == []
    assert harness.port_mock.upserted_entities == []


@pytest.mark.asyncio
async def test_a_grouped_entry_is_mapped_through_every_block_of_the_resource() -> None:
    resources = [_resource("shared"), _resource("shared"), _resource(None)]
    harness, parse_items = _harness(resources=resources)
    _mark_dsp(harness)
    _raw(harness, [{"id": 1}], resourceId="shared")

    await harness._materialize_dsp_entities()

    assert [call.args[0] for call in parse_items.await_args_list] == resources[:2]


@pytest.mark.asyncio
async def test_items_to_parse_pages_are_expanded_before_mapping() -> None:
    harness, parse_items = _harness(resources=[_resource(items_to_parse=".children")])
    _mark_dsp(harness)
    _raw(harness, [{"children": [1, 2]}])

    async def expand(*_: Any, **__: Any) -> Any:
        yield [{"item": 1}, {"item": 2}]

    with patch("port_ocean.integration_testing.harness.handle_items_to_parse", expand):
        await harness._materialize_dsp_entities()

    assert parse_items.await_args is not None
    assert parse_items.await_args.args[1] == [{"item": 1}, {"item": 2}]


@pytest.mark.asyncio
async def test_mapping_errors_are_returned() -> None:
    harness, parse_items = _harness()
    _mark_dsp(harness)
    boom = ValueError("bad mapping")
    parse_items.return_value = SimpleNamespace(
        errors=[boom], entity_selector_diff=SimpleNamespace(passed=[])
    )
    _raw(harness, [{}])

    assert await harness._materialize_dsp_entities() == [boom]
