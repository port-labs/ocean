"""A full resync against a mocked Notion API, through the default mapping."""

import json
import os
from typing import Any

import httpx
import yaml  # type: ignore[import-untyped]
from port_ocean.integration_testing import (
    BaseIntegrationTest,
    InterceptTransport,
    ResyncResult,
)

from tests.payloads import (
    CHILD_PAGE_ID,
    COMMENT_ID,
    DATA_SOURCE_ID,
    DATABASE_ID,
    PAGE_ID,
    USER_ID,
    comment,
    data_source,
    database,
    page,
    user,
    workspace_page,
)

INTEGRATION_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
API = "https://api.notion.test/v1"


def _list(results: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "json": {
            "object": "list",
            "results": results,
            "has_more": False,
            "next_cursor": None,
        }
    }


def _search(request: httpx.Request) -> dict[str, Any]:
    wanted = json.loads(request.content)["filter"]["value"]
    if wanted == "data_source":
        return _list([data_source()])
    return _list([workspace_page(), page(status="In progress")])


class TestNotionResync(BaseIntegrationTest):
    integration_path = INTEGRATION_PATH

    def create_third_party_transport(self) -> InterceptTransport:
        t = InterceptTransport(strict=True)
        t.add_route("GET", f"{API}/users", _list([user()]))
        t.add_route("POST", f"{API}/search", _search)
        t.add_route("GET", f"{API}/databases/{DATABASE_ID}", {"json": database()})
        t.add_route(
            "GET",
            lambda r: r.url.path.endswith("/comments")
            and r.url.params["block_id"] == CHILD_PAGE_ID,
            _list([comment()]),
        )
        t.add_route(
            "GET",
            lambda r: r.url.path.endswith("/comments")
            and r.url.params["block_id"] == PAGE_ID,
            _list([]),
        )
        return t

    def create_mapping_config(self) -> dict[str, Any]:
        with open(f"{INTEGRATION_PATH}/.port/resources/port-app-config.yml") as f:
            return yaml.safe_load(f)

    def create_integration_config(self) -> dict[str, Any]:
        return {
            "integration": {
                "identifier": "notion-test",
                "type": "notion",
                "config": {"notion_token": "ntn_test", "notion_base_url": API},
            }
        }

    async def test_resync_maps_every_kind(self, resync: ResyncResult) -> None:
        assert not resync.errors, resync.errors
        by_id = {(e["blueprint"], e["identifier"]): e for e in resync.upserted_entities}

        assert (
            by_id[("notionUser", USER_ID)]["properties"]["email"] == "ada@example.test"
        )

        db = by_id[("notionDatabase", DATABASE_ID)]
        assert db["title"] == "Tasks"
        assert db["properties"]["dataSourceCount"] == 1
        assert not db.get("relations")

        ds = by_id[("notionDataSource", DATA_SOURCE_ID)]
        assert ds["relations"]["database"] == DATABASE_ID
        assert ds["properties"]["statusOptions"] == [
            "Not started",
            "In progress",
            "Done",
        ]
        assert ds["properties"]["propertiesSchema"]["Status"] == {
            "id": "stat",
            "type": "status",
        }

        row = by_id[("notionPage", CHILD_PAGE_ID)]
        assert row["title"] == "Ship it"
        assert row["properties"]["status"] == "In progress"
        assert row["relations"]["dataSource"] == DATA_SOURCE_ID
        assert row["relations"]["parentPage"] is None
        assert row["relations"]["lastEditedBy"] == USER_ID

        home = by_id[("notionPage", PAGE_ID)]
        assert home["title"] == "Home"
        assert home["properties"]["status"] is None

        note = by_id[("notionComment", COMMENT_ID)]
        assert note["title"] == "Looks good to me"
        assert note["relations"]["page"] == CHILD_PAGE_ID
        assert note["relations"]["author"] == USER_ID
