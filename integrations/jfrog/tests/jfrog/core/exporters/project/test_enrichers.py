from typing import Any

from jfrog.core.exporters.project.enrichers import MembersEnricher
from jfrog.helpers.exceptions import JFrogPermissionError
from tests.helpers import mock_client


async def test_members_are_returned_in_item_order() -> None:
    client = mock_client(
        {
            f"access/api/v1/projects/{key}/{kind}": {
                "members": [{"name": f"{key}-{kind}"}]
            }
            for key in ("a", "b", "c")
            for kind in ("groups", "users")
        }
    )
    items = [{"project_key": key} for key in ("c", "a", "b")]
    fields = await MembersEnricher(client).enrich(items)
    assert [f["members"][0]["name"] for f in fields] == [
        "c-groups",
        "a-groups",
        "b-groups",
    ]
    assert fields[0]["members"][1] == {"name": "c-users", "type": "user"}
    # The enricher returns new fields only.
    assert items[0] == {"project_key": "c"}


async def test_project_without_member_access_gets_no_members() -> None:
    def forbidden(**_: Any) -> None:
        raise JFrogPermissionError("GET", "access/api/v1/projects/a/groups")

    client = mock_client(
        {
            "access/api/v1/projects/a/groups": forbidden,
            "access/api/v1/projects/a/users": forbidden,
        }
    )
    assert await MembersEnricher(client).enrich([{"project_key": "a"}]) == [
        {"members": []}
    ]
