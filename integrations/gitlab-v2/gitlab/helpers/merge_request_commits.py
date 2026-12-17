import re
from typing import Any

from pydantic.v1 import BaseModel, Extra

from gitlab.helpers.merge_request_comments import GitlabMergeRequestNoteAuthor
from gitlab.helpers.utils import is_bot_member

_CO_AUTHOR_EMAIL_RE = re.compile(
    r"^Co-authored-by:.*<([^>]+)>",
    re.IGNORECASE | re.MULTILINE,
)
_GITLAB_NOREPLY_LOGIN = re.compile(
    r"^(?:\d+\+)?(?P<login>[^+@]+)@users\.noreply\.gitlab\.com$",
    re.IGNORECASE,
)


class GitlabMergeRequestCommitAuthor(BaseModel):
    """Optional user object when a payload includes embedded GitLab author metadata."""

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


def _commit_author_login(
    author_name: str | None,
    author_email: str | None,
    *,
    coding_agent_logins: frozenset[str],
) -> str | None:
    """Infer GitLab login from git author metadata on MR commits.

    ``GET .../merge_requests/:iid/commits`` only returns ``author_name`` and
    ``author_email``. A GitLab noreply address yields the username directly; otherwise
    we take the email local-part and git author name as candidates and return the
    first that looks like a bot or a configured coding agent.
    """
    if author_email:
        noreply = _GITLAB_NOREPLY_LOGIN.match(author_email.strip())
        if noreply:
            return noreply.group("login")

    candidates: list[str] = []
    if author_email:
        candidates.append(author_email.strip().rsplit("@", 1)[0])
    if author_name:
        candidates.append(author_name.strip())

    for login in candidates:
        if is_bot_member({"username": login}) or login.lower() in coding_agent_logins:
            return login
    return None


def _author_identity_for_role(
    commit: GitlabMergeRequestCommit,
    *,
    coding_agent_logins: frozenset[str],
) -> GitlabMergeRequestNoteAuthor:
    author = commit.author
    if author is not None:
        return GitlabMergeRequestNoteAuthor(
            username=author.username,
            name=author.name or commit.author_name,
            bot=author.bot,
            user_type=author.user_type,
        )
    login = _commit_author_login(
        commit.author_name,
        commit.author_email,
        coding_agent_logins=coding_agent_logins,
    )
    return GitlabMergeRequestNoteAuthor(username=login, name=commit.author_name)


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
    author_login = (
        parsed.author.username
        if parsed.author is not None and parsed.author.username
        else _commit_author_login(
            parsed.author_name,
            parsed.author_email,
            coding_agent_logins=coding_agent_logins,
        )
    )
    return {
        "sha": parsed.id,
        "authored_at": parsed.authored_date,
        "author_name": parsed.author_name,
        "author_email": parsed.author_email,
        "author_login": author_login,
        "author_role": _author_identity_for_role(
            parsed, coding_agent_logins=coding_agent_logins
        ).author_role(coding_agent_logins=coding_agent_logins),
        "co_author_emails": parse_co_author_emails(parsed.message),
        "is_merge": len(parsed.parent_ids or []) > 1,
    }
