import re
from typing import Any

from pydantic.v1 import BaseModel, Extra

from gitlab.helpers.merge_request_comments import GitlabMergeRequestNoteAuthor

_CO_AUTHOR_EMAIL_RE = re.compile(
    r"^Co-authored-by:.*<([^>]+)>",
    re.IGNORECASE | re.MULTILINE,
)


class GitlabMergeRequestCommitAuthor(BaseModel):
    """GitLab user on a merge-request commit when the API includes ``author``."""

    username: str | None = None
    name: str | None = None
    bot: bool | None = None
    user_type: str | None = None

    class Config:
        extra = Extra.allow


class GitlabMergeRequestCommit(BaseModel):
    """GitLab MR commit list item (REST)."""

    id: str | None = None
    author_name: str | None = None
    author_email: str | None = None
    authored_date: str | None = None
    message: str | None = None
    parent_ids: list[str] | None = None
    author: GitlabMergeRequestCommitAuthor | None = None

    class Config:
        extra = Extra.allow


def parse_co_author_emails(message: str | None) -> list[str]:
    """Return co-author emails from ``Co-authored-by:`` trailers in a commit message."""
    if not message:
        return []
    seen: set[str] = set()
    emails: list[str] = []
    for match in _CO_AUTHOR_EMAIL_RE.finditer(message):
        email = match.group(1).strip().lower()
        if email and email not in seen:
            seen.add(email)
            emails.append(email)
    return emails


def _author_identity_for_role(
    commit: GitlabMergeRequestCommit,
) -> GitlabMergeRequestNoteAuthor:
    author = commit.author
    if author is not None:
        return GitlabMergeRequestNoteAuthor(
            username=author.username,
            name=author.name or commit.author_name,
            bot=author.bot,
            user_type=author.user_type,
        )
    return GitlabMergeRequestNoteAuthor(name=commit.author_name)


def normalize_merge_request_commit(
    commit: dict[str, Any],
    *,
    coding_agent_logins: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Normalize a GitLab MR commit for ``_pull_request.commits`` and ``__commits``.

    Role is derived only from the primary author. Co-authors appear in
    ``co_author_emails`` and never change ``author_role``.
    """
    parsed = GitlabMergeRequestCommit.parse_obj(commit)
    return {
        "sha": parsed.id,
        "authored_at": parsed.authored_date,
        "author_name": parsed.author_name,
        "author_email": parsed.author_email,
        "author_login": (
            parsed.author.username if parsed.author is not None else None
        ),
        "author_role": _author_identity_for_role(parsed).author_role(
            coding_agent_logins=coding_agent_logins
        ),
        "co_author_emails": parse_co_author_emails(parsed.message),
        "is_merge": len(parsed.parent_ids or []) > 1,
    }
