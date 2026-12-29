from port_ocean.core.handlers.port_app_config.validators import (
    get_port_app_config_kinds,
    validate_and_get_config_schema,
)

from notion.config.port_app_config import NotionPortAppConfig
from notion.kinds import ObjectKind


def test_config_schema_builds_so_ocean_syncs_definitions() -> None:
    # Ocean skips syncing the mapping definitions to Port when a selector or
    # resource field lacks a title or description.
    assert validate_and_get_config_schema(NotionPortAppConfig)


def test_every_kind_is_in_the_config() -> None:
    assert set(get_port_app_config_kinds(NotionPortAppConfig)) == set(ObjectKind)


def test_data_source_ids_are_normalized_to_notions_form() -> None:
    from notion.config.selectors import NotionCommentSelector, NotionPageSelector

    raw = {"query": "true", "dataSourceIds": ["44485CB5378481ECB5CFCB9D85DA6E80"]}
    for selector in (NotionPageSelector, NotionCommentSelector):
        assert selector.parse_obj(raw).data_source_ids == [
            "44485cb5-3784-81ec-b5cf-cb9d85da6e80"
        ]
