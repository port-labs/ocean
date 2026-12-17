from typing import Any

from jfrog.helpers.utils import aql_json

PROPERTY_FIELDS = (
    "key",
    "value",
    "item.repo",
    "item.path",
    "item.name",
    "item.created",
    "item.modified",
    "item.size",
)


def manifest_query(extra: dict[str, Any]) -> str:
    """Properties of the tag manifests matching ``extra``, one row per
    property. ``*manifest.json`` also covers multi-arch ``list.manifest.json``.
    The sort keeps offset paging stable."""
    criteria = {"item.name": {"$match": "*manifest.json"}, **extra}
    return (
        f"properties.find({aql_json(criteria)})"
        f".include({aql_json(PROPERTY_FIELDS)[1:-1]})"
        '.sort({"$asc":["item.repo","item.path","key"]})'
    )
