import re
from typing import Any

from pydantic.v1 import BaseModel, Extra

from gitlab.helpers.merge_request_comments import GitlabMergeRequestNoteAuthor
from gitlab.helpers.utils import is_bot_member

_CO_AUTHOR_EMAIL_RE = re.compile(
    r"^Co-authored-by:.*<([^>]+)>",
    re.IGNORECASE | re.MULTILINE,
)
_CO_AUTHOR_IN_TRAILER_VALUE = re.compile(r"<([^>]+)>")
_GITLAB_NOREPLY_LOGIN = re.compile(
    r"^(?:\d+\+)?(?P<login>[^+@]+)@users\.noreply\.gitlab\.com$",
    re.IGNORECASE,
)
_CO_AUTHOR_TRAILER_KEY = "co-authored-by"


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
    trailers: dict[str, Any] | None = None
    extended_trailers: dict[str, Any] | None = None
    author: GitlabMergeRequestNoteAuthor | None = None

    class Config:
        extra = Extra.allow


def parse_co_author_emails(message: str | None) -> list[str]:
    """Return co-author emails from ``Co-authored-by:`` lines in a commit message."""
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


def _co_author_trailer_values(
    trailers: dict[str, Any] | None,
) -> list[str]:
    if not isinstance(trailers, dict):
        return []
    for key, raw in trailers.items():
        if key.lower() == _CO_AUTHOR_TRAILER_KEY:
            if isinstance(raw, list):
                return [str(item) for item in raw if item is not None]
            elif raw is not None:
                return [str(raw)]
    return []


def _email_from_co_author_trailer_value(value: str) -> str | None:
    match = _CO_AUTHOR_IN_TRAILER_VALUE.search(value)
    if match:
        return match.group(1).strip().lower()
    stripped = value.strip()
    if "@" in stripped:
        return stripped.lower()
    return None


def co_author_emails_for_commit(
    *,
    message: str | None,
    trailers: dict[str, Any] | None = None,
    extended_trailers: dict[str, Any] | None = None,
) -> list[str]:
    """Co-author emails from GitLab-parsed trailers, falling back to the message body."""
    seen: set[str] = set()
    emails: list[str] = []

    for value in [
        *_co_author_trailer_values(trailers),
        *_co_author_trailer_values(extended_trailers),
    ]:
        email = _email_from_co_author_trailer_value(value)
        if email and email not in seen:
            seen.add(email)
            emails.append(email)

    return emails or parse_co_author_emails(message)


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
    identity = _author_identity_for_role(
        parsed, coding_agent_logins=coding_agent_logins
    )
    return {
        "sha": parsed.id,
        "authored_at": parsed.authored_date,
        "author_name": parsed.author_name,
        "author_email": parsed.author_email,
        "author_login": identity.username,
        "author_role": identity.author_role(coding_agent_logins=coding_agent_logins),
        "co_author_emails": co_author_emails_for_commit(
            message=parsed.message,
            trailers=parsed.trailers,
            extended_trailers=parsed.extended_trailers,
        ),
        "is_merge": len(parsed.parent_ids or []) > 1,
    }
