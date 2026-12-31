from typing import Any

from jfrog.helpers.utils import aql_json

ITEM_FIELDS = (
    "repo",
    "path",
    "name",
    "size",
    "created",
    "modified",
    "created_by",
    "modified_by",
    "sha256",
    "actual_sha1",
    "actual_md5",
)


def items_query(criteria: dict[str, Any]) -> str:
    base = {
        "type": "file",
        # Skips package-manager metadata folders such as .npm/ and .jfrog/,
        # but keeps files at the repository root (path ".").
        "path": {"$nmatch": ".?*"},
        # Skips Docker layers, which some non-Docker repositories also hold.
        "name": {"$nmatch": "sha256__*"},
        **criteria,
    }
    return (
        f"items.find({aql_json(base)}).include({aql_json(ITEM_FIELDS)[1:-1]})"
        '.sort({"$asc":["repo","path","name"]})'
    )
