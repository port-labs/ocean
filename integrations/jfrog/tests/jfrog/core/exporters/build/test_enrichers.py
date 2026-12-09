from typing import Any

from jfrog.core.exporters.build.enrichers import VcsEnricher
from jfrog.helpers.exceptions import JFrogApiError
from tests.helpers import mock_client


def build(name: str, number: str, project: str | None = None) -> dict[str, Any]:
    return {"name": name, "projectKey": project, "latest": {"number": number}}


async def test_vcs_is_returned_in_item_order() -> None:
    client = mock_client(
        {
            f"artifactory/api/build/{name}/1": {
                "buildInfo": {"vcs": [{"revision": name}]}
            }
            for name in ("a", "b", "c")
        }
    )
    fields = await VcsEnricher(client).enrich([build(n, "1") for n in "cab"])
    assert [f["vcs"][0]["revision"] for f in fields] == ["c", "a", "b"]


async def test_build_names_are_url_encoded() -> None:
    client = mock_client({"artifactory/api/build/team%2Fsvc/1%2B2": {"buildInfo": {}}})
    assert await VcsEnricher(client).enrich([build("team/svc", "1+2")]) == [{"vcs": []}]


async def test_unreadable_build_info_adds_nothing() -> None:
    def failing(**_: Any) -> None:
        raise JFrogApiError("boom", status_code=500)

    client = mock_client({"artifactory/api/build/a/1": failing})
    # A missing build (404 is ignored, so the body is None) adds nothing either.
    assert await VcsEnricher(client).enrich([build("a", "1"), build("gone", "1")]) == [
        {},
        {},
    ]
