import pytest

from jfrog.helpers.exceptions import JFrogConfigError
from jfrog.helpers.utils import (
    aql_or,
    chunked,
    resolve_host_url,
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
    with pytest.raises(JFrogConfigError):
        resolve_host_url(url)


def test_aql_or_and_chunked() -> None:
    assert aql_or("repo", ["a", "b"]) == {"$or": [{"repo": "a"}, {"repo": "b"}]}
    assert chunked(["a", "b", "c"], 2) == [["a", "b"], ["c"]]
