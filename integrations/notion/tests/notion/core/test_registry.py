from typing import Any

from notion.config.resources import (
    NotionCommentResourceConfig,
    NotionPageResourceConfig,
)
from notion.core.exporters.comment import ListCommentOptions
from notion.core.exporters.page import ListPageOptions
from notion.core.registry import KIND_REGISTRY, resolve_spec
from notion.kinds import ObjectKind


def _config(cls: Any, kind: str, **selector: object) -> Any:
    return cls.parse_obj(
        {
            "kind": kind,
            "selector": {"query": "true", **selector},
            "port": {"entity": {"mappings": {"identifier": ".id", "blueprint": '"x"'}}},
        }
    )


def test_every_kind_is_registered() -> None:
    assert set(KIND_REGISTRY) == set(ObjectKind)


def test_unknown_kind_has_no_spec() -> None:
    assert resolve_spec("not-a-kind") is None


def test_page_options_come_from_the_selector() -> None:
    config = _config(NotionPageResourceConfig, "page", dataSourceIds=["ds-1"])
    options = KIND_REGISTRY[ObjectKind.PAGE].build_options(config)
    assert options == ListPageOptions(data_source_ids=["ds-1"])


def test_selector_defaults_to_every_page() -> None:
    config = _config(NotionCommentResourceConfig, "comment")
    options = KIND_REGISTRY[ObjectKind.COMMENT].build_options(config)
    assert options == ListCommentOptions(data_source_ids=[])
