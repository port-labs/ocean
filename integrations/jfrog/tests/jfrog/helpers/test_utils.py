import pytest

from jfrog.helpers.utils import (
    aql_or,
    chunked,
    resolve_host_url,
    split_image_path,
)


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://acme.jfrog.io", "https://acme.jfrog.io"),
        ("https://acme.jfrog.io/artifactory/", "https://acme.jfrog.io"),
        ("acme.jfrog.io", "https://acme.jfrog.io"),
        ("http://localhost:8082/ui", "http://localhost:8082"),
    ],
)
def test_resolve_host_url(url: str, expected: str) -> None:
    assert resolve_host_url(url) == expected


@pytest.mark.parametrize("url", [None, "", "ftp://acme.jfrog.io"])
def test_resolve_host_url_rejects_invalid(url: str | None) -> None:
    with pytest.raises(ValueError):
        resolve_host_url(url)


def test_split_image_path() -> None:
    assert split_image_path("acme/base-node/16") == ("acme/base-node", "16")


def test_aql_or_and_chunked() -> None:
    assert aql_or("repo", ["a", "b"]) == {"$or": [{"repo": "a"}, {"repo": "b"}]}
    assert chunked(["a", "b", "c"], 2) == [["a", "b"], ["c"]]
