from datetime import datetime
from typing import Any

from jfrog.helpers.utils import aql_json

RUN_FIELDS = ("name", "number", "started", "repo", "url", "created_by")
PROMOTION_FIELDS = (
    "status",
    "comment",
    "created",
    "created_by",
    "user",
    "build.name",
    "build.number",
    "build.repo",
)


def _aql_time(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def runs_query(since: datetime, extra: dict[str, Any] | None = None) -> str:
    """Runs started since ``since``. Sorted so a build's runs are next to
    each other and offset paging is stable."""
    criteria = {"started": {"$gte": _aql_time(since)}, **(extra or {})}
    return (
        f"builds.find({aql_json(criteria)}).include({aql_json(RUN_FIELDS)[1:-1]})"
        '.sort({"$asc":["repo","name","number","started"]})'
    )


def promotions_query(since: datetime, extra: dict[str, Any] | None = None) -> str:
    """Promotions since ``since``, oldest first."""
    criteria = {"created": {"$gte": _aql_time(since)}, **(extra or {})}
    return (
        f"build.promotions.find({aql_json(criteria)})"
        f".include({aql_json(PROMOTION_FIELDS)[1:-1]})"
        '.sort({"$asc":["created","build.name","build.number"]})'
    )
