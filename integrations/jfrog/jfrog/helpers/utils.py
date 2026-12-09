from enum import StrEnum
from typing import Any, TypeVar
from urllib.parse import urlparse

from jfrog.helpers.exceptions import JFrogConfigError

T = TypeVar("T")


class ObjectKind(StrEnum):
    PROJECT = "project"
    REPOSITORY = "repository"
    BUILD = "build"
    DOCKER_TAG = "dockerTag"
    ARTIFACT = "artifact"
    VULNERABILITY = "vulnerability"


# Build runs of repos outside any project live in this build-info repo.
DEFAULT_BUILD_INFO_REPO = "artifactory-build-info"
REMOTE_CACHE_SUFFIX = "-cache"


def resolve_host_url(url: str | None) -> str:
    """Return the JFrog platform origin, e.g. https://acme.jfrog.io."""
    text = (url or "").strip()
    parsed = urlparse(text if "://" in text else f"https://{text}")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise JFrogConfigError(
            "jfrogHostUrl must be a URL such as https://acme.jfrog.io."
        )
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{parsed.hostname}{port}"


def split_image_path(path: str) -> tuple[str, str]:
    """`acme/base-node/16` -> (`acme/base-node`, `16`)."""
    image, _, tag = path.rpartition("/")
    return image, tag


def is_tag_folder(path: str) -> bool:
    """Whether a manifest's folder is a tag (``image/tag``). The child
    manifests of a multi-arch image sit in ``sha256:...`` folders."""
    return not path.rpartition("/")[2].startswith("sha256:")


def aql_or(field: str, values: list[str]) -> dict[str, Any]:
    """AQL has no `$in`; an `$or` of equalities does the same."""
    return {"$or": [{field: value} for value in values]}


def chunked(values: list[T], size: int) -> list[list[T]]:
    return [values[i : i + size] for i in range(0, len(values), size)]
