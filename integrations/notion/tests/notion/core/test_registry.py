from unittest.mock import MagicMock, patch

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from notion.config.resources import NotionPageResourceConfig
from notion.core.exporters.page import ListPageOptions
from notion.core.registry import KIND_REGISTRY
from notion.core.resync import incremental_resync_kind, resync_kind
from notion.kinds import ObjectKind
from tests.helpers import collect


def test_every_kind_has_a_registry_entry() -> None:
    assert set(KIND_REGISTRY) == set(ObjectKind)


def _page_config() -> NotionPageResourceConfig:
    return NotionPageResourceConfig.parse_obj(
        {
            "kind": "page",
            "selector": {
                "query": "true",
                "dataSourceIds": ["44485CB5378481ECB5CFCB9D85DA6E80"],
            },
            "port": {"entity": {"mappings": {"identifier": ".id", "blueprint": '"x"'}}},
        }
    )


def test_page_options_come_from_the_selector() -> None:
    options = KIND_REGISTRY[ObjectKind.PAGE].build_options(_page_config())
    assert options == ListPageOptions(
        data_source_ids=["44485cb5-3784-81ec-b5cf-cb9d85da6e80"]
    )


async def test_incremental_resync_skips_full_resync_only_kinds() -> None:
    config = MagicMock(spec=ResourceConfig)
    with patch("notion.core.resync.create_notion_client") as create:
        assert await collect(incremental_resync_kind(ObjectKind.USER, config)) == []
        assert await collect(resync_kind("not-a-kind", config)) == []
    create.assert_not_called()
