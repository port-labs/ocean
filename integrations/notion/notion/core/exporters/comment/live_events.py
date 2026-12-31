"""Notion webhook events for comments. They need the Read comments capability."""

COMMENT_EVENTS = frozenset({"comment.created", "comment.updated", "comment.deleted"})
