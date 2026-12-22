from typing import Any

from github.core.exporters.pull_request_exporter.utils import (
    _normalize_pull_request_comment,
)
from github.helpers.pull_request_comments import (
    CommentType,
    is_dismissed_review_summary,
)


def _author_login(author: dict[str, Any] | None) -> str | None:
    if not isinstance(author, dict):
        return None
    return author.get("login")


def _map_issue_comment(node: dict[str, Any]) -> dict[str, Any]:
    created = node.get("createdAt")
    updated = node.get("updatedAt")
    return {
        "id": node.get("databaseId"),
        "body": node.get("body"),
        "created_at": created,
        "updated_at": updated,
        "html_url": node.get("url"),
        "user": {"login": _author_login(node.get("author"))},
    }


def _map_review(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": node.get("databaseId"),
        "body": node.get("body"),
        "submitted_at": node.get("submittedAt"),
        "html_url": node.get("url"),
        "user": {"login": _author_login(node.get("author"))},
        "state": node.get("state"),
    }


def _map_review_comment(node: dict[str, Any]) -> dict[str, Any]:
    created = node.get("createdAt")
    updated = node.get("updatedAt")
    return {
        "id": node.get("databaseId"),
        "body": node.get("body"),
        "created_at": created,
        "updated_at": updated,
        "html_url": node.get("url"),
        "path": node.get("path"),
        "user": {"login": _author_login(node.get("author"))},
    }


def _take_last(
    items: list[dict[str, Any]], *, sort_key: str, limit: int
) -> list[dict[str, Any]]:
    if len(items) <= limit:
        return items
    ordered = sorted(items, key=lambda item: item.get(sort_key) or "")
    return ordered[-limit:]


def pull_request_comments_from_graphql_node(
    pr_node: dict[str, Any],
    *,
    repo_name: str,
    pr_number: int,
    comment_types: frozenset[CommentType],
    max_per_kind: int,
) -> list[dict[str, Any]]:
    """Map GraphQL pullRequest comment fields into REST-shaped ``__comments`` items."""
    normalized: list[dict[str, Any]] = []

    if "comment" in comment_types:
        for node in (pr_node.get("comments") or {}).get("nodes") or []:
            normalized.append(
                _normalize_pull_request_comment(
                    _map_issue_comment(node),
                    repo_name=repo_name,
                    pull_request_number=pr_number,
                    comment_type="comment",
                )
            )

    if "review" in comment_types:
        inline_raw: list[dict[str, Any]] = []
        for thread in (pr_node.get("reviewThreads") or {}).get("nodes") or []:
            for node in (thread.get("comments") or {}).get("nodes") or []:
                inline_raw.append(_map_review_comment(node))
        for raw in _take_last(inline_raw, sort_key="created_at", limit=max_per_kind):
            normalized.append(
                _normalize_pull_request_comment(
                    raw,
                    repo_name=repo_name,
                    pull_request_number=pr_number,
                    comment_type="review",
                )
            )

    if "review-summary" in comment_types:
        for node in (pr_node.get("reviews") or {}).get("nodes") or []:
            mapped = _map_review(node)
            if is_dismissed_review_summary(mapped):
                continue
            normalized.append(
                _normalize_pull_request_comment(
                    mapped,
                    repo_name=repo_name,
                    pull_request_number=pr_number,
                    comment_type="review-summary",
                )
            )

    return normalized
