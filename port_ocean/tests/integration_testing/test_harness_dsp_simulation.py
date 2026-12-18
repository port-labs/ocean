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


def _config(
    resources: list[Any] | None = None,
    create_missing_related_entities: bool = True,
    entity_deletion_threshold: float = 0.9,
) -> Any:
    return SimpleNamespace(
        resources=resources or [_resource()],
        create_missing_related_entities=create_missing_related_entities,
        entity_deletion_threshold=entity_deletion_threshold,
    )


def _harness(
    search: list[dict[str, Any]] | None = None,
    blueprints: dict[str, dict[str, Any]] | None = None,
    dsp_enabled: bool = False,
) -> tuple[IntegrationTestHarness, AsyncMock]:
    harness = IntegrationTestHarness(
        integration_path=".",
        port_mapping_config={"resources": []},
        third_party_transport=MagicMock(),
        port_search_entities_response=search,
        port_blueprints=blueprints,
        dsp_enabled=dsp_enabled,
    )
    ocean: Any = MagicMock()
    parse_items = AsyncMock(
        return_value=SimpleNamespace(
            errors=[], entity_selector_diff=SimpleNamespace(passed=[])
        )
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


def test_deletes_entities_missing_after_a_clean_resync() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b"), _entity("c")])
    harness.port_mock.upserted_entities.extend([_entity("a"), _entity("b")])

    reason = harness._simulate_dsp_deletions(_config())

    assert harness.port_mock.deleted_entities == [_entity("c")]
    assert reason is None


def test_skips_deletes_when_an_upserted_identifier_is_a_search_query() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b")])
    harness.port_mock.upserted_entities.append(_entity({"combinator": "and"}))

    reason = harness._simulate_dsp_deletions(_config())

    assert harness.port_mock.deleted_entities == []
    assert reason == "an upserted entity identifier is a search query"


def test_skips_deletes_when_a_relation_is_a_search_query() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b")])
    harness.port_mock.upserted_entities.append(
        _entity("c", relations={"owner": {"combinator": "and"}})
    )

    reason = harness._simulate_dsp_deletions(_config())

    assert harness.port_mock.deleted_entities == []
    assert reason == "a relation target is a search query"


def test_a_numeric_relation_target_is_an_identifier_not_a_query() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("7"), _entity("stale")])
    harness.port_mock.upserted_entities.append(_entity("a", relations={"owner": 7}))

    harness._simulate_dsp_deletions(_config())

    assert harness.port_mock.deleted_entities == [_entity("stale")]


def test_keeps_entities_that_kept_entities_relate_to() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("owner"), _entity("stale")])
    harness.port_mock.upserted_entities.append(
        _entity("a", relations={"owner": "owner"})
    )

    harness._simulate_dsp_deletions(_config())

    assert harness.port_mock.deleted_entities == [_entity("stale")]


def test_related_retention_matches_the_target_blueprint_when_known() -> None:
    harness, _ = _harness(
        search=[_entity("owner", "team"), _entity("owner", "other")],
        blueprints={"service": {"relations": {"owner": {"target": "team"}}}},
    )
    harness.port_mock.upserted_entities.append(
        _entity("svc", "service", relations={"owner": "owner"})
    )

    harness._simulate_dsp_deletions(_config(entity_deletion_threshold=1))

    assert harness.port_mock.deleted_entities == [_entity("owner", "other")]


def test_entities_the_dsp_already_deleted_are_not_recorded_twice() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b")])
    harness.port_mock.upserted_entities.append(_entity("a"))
    harness._record_deletion("bp", "b")

    harness._simulate_dsp_deletions(_config())

    assert harness.port_mock.deleted_entities == [_entity("b")]


def test_deletes_related_entities_when_missing_related_creation_is_off() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("owner")])
    harness.port_mock.upserted_entities.append(
        _entity("a", relations={"owner": "owner"})
    )

    harness._simulate_dsp_deletions(_config(create_missing_related_entities=False))

    assert harness.port_mock.deleted_entities == [_entity("owner")]


def test_a_delete_disabled_resource_protects_its_blueprint_without_output() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b", "kept")])
    config = _config(
        [_resource(enable_delete=False, blueprint='"kept"'), _resource()],
        entity_deletion_threshold=1,
    )

    harness._simulate_dsp_deletions(config)

    assert harness.port_mock.deleted_entities == [_entity("a")]


@pytest.mark.parametrize("blueprint", [".kind", '"a" + .kind', '"\\(.kind)"'])
def test_skips_deletes_when_a_delete_disabled_blueprint_is_not_a_literal(
    blueprint: str,
) -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b")])
    config = _config([_resource(enable_delete=False, blueprint=blueprint)])

    reason = harness._simulate_dsp_deletions(config)

    assert harness.port_mock.deleted_entities == []
    assert reason == "a delete-protected blueprint is not a literal"


def test_the_threshold_applies_to_all_candidates_before_protection() -> None:
    harness, _ = _harness(
        search=[_entity("a"), _entity("b", "kept"), _entity("c", "kept")]
    )
    harness.port_mock.upserted_entities.append(_entity("a"))
    config = _config(
        [_resource(enable_delete=False, blueprint='"kept"')],
        entity_deletion_threshold=0.5,
    )

    harness._simulate_dsp_deletions(config)

    assert harness.port_mock.deleted_entities == []


def test_skips_deletes_above_the_deletion_threshold() -> None:
    harness, _ = _harness(search=[_entity("a"), _entity("b"), _entity("c")])
    harness.port_mock.upserted_entities.append(_entity("a"))

    harness._simulate_dsp_deletions(_config(entity_deletion_threshold=0.5))

    assert harness.port_mock.deleted_entities == []


def test_only_a_resync_level_notification_marks_a_dsp_run() -> None:
    harness, _ = _harness()
    harness.port_mock.lifecycle_requests.append(
        ("/v1/lifecycle/sync-1/kind", {"status": "started"})
    )
    assert harness._ran_through_dsp() is False

    harness.port_mock.lifecycle_requests.append(
        ("/v1/lifecycle/sync-1", {"status": "started"})
    )
    assert harness._ran_through_dsp() is True


@pytest.mark.asyncio
async def test_a_resync_without_lifecycle_notifications_is_not_a_dsp_run() -> None:
    harness, _ = _harness()
    _raw(harness, [{}])

    assert harness._ran_through_dsp() is False


@pytest.mark.asyncio
async def test_a_grouped_entry_is_mapped_through_every_block_of_the_resource() -> None:
    resources = [_resource("shared"), _resource("shared"), _resource(None)]
    harness, parse_items = _harness()
    _raw(harness, [{"id": 1}], resourceId="shared")

    await harness._materialize_dsp_entities(_config(resources))

    assert [call.args[0] for call in parse_items.await_args_list] == resources[:2]


@pytest.mark.asyncio
async def test_items_to_parse_pages_are_expanded_before_mapping() -> None:
    harness, parse_items = _harness()
    _raw(harness, [{"children": [1, 2]}])

    async def expand(*_: Any, **__: Any) -> Any:
        yield [{"item": 1}, {"item": 2}]

    with patch("port_ocean.integration_testing.harness.handle_items_to_parse", expand):
        await harness._materialize_dsp_entities(
            _config([_resource(items_to_parse=".children")])
        )

    assert parse_items.await_args is not None
    assert parse_items.await_args.args[1] == [{"item": 1}, {"item": 2}]


@pytest.mark.asyncio
async def test_mapping_errors_are_returned() -> None:
    harness, parse_items = _harness()
    boom = ValueError("bad mapping")
    parse_items.return_value = SimpleNamespace(
        errors=[boom], entity_selector_diff=SimpleNamespace(passed=[])
    )
    _raw(harness, [{}])

    assert await harness._materialize_dsp_entities(_config()) == [boom]


@pytest.mark.asyncio
async def test_dsp_enabled_fails_when_the_resync_did_not_run_through_the_dsp() -> None:
    harness, _ = _harness(dsp_enabled=True)
    harness._ocean.integration.sync_raw_all = AsyncMock(return_value=True)  # type: ignore[union-attr]

    with pytest.raises(AssertionError, match="did not run through the DSP"):
        await harness.trigger_resync()


@pytest.mark.asyncio
async def test_a_raised_error_is_not_hidden_by_the_dsp_path_assertion() -> None:
    harness, _ = _harness(dsp_enabled=True)
    boom = RuntimeError("config fetch failed")
    harness._ocean.integration.sync_raw_all = AsyncMock(side_effect=boom)  # type: ignore[union-attr]

    result = await harness.trigger_resync()

    assert result.errors == [boom]
    assert result.deletions_skipped_reason == "the resync did not complete cleanly"
