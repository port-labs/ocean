import json
import re
from copy import deepcopy
from dataclasses import dataclass
from enum import IntEnum
from enum import StrEnum
from typing import Any, Optional, Union

from loguru import logger
from wcmatch import glob
from yaml import YAMLError, safe_load

# matches dotfiles Matching is case-sensitive, like git paths.
PATH_GLOB_FLAGS = glob.GLOBSTAR | glob.DOTGLOB
# Same, ignoring case; used to discover files whose casing varies (e.g. SKILL.md).
CASE_INSENSITIVE_PATH_GLOB_FLAGS = PATH_GLOB_FLAGS | glob.IGNORECASE

# GitLab project/group access-token bots have system-generated usernames like
# "project_<id>_bot_<hex>" or "group_<id>_bot_<hex>".  The members/all API
# does NOT return a `bot` field, so we fall back to pattern detection.
_BOT_USERNAME_RE = re.compile(r"^(?:project|group)_\d+_bot_[a-f0-9]+$")


def is_bot_member(member: dict[str, Any]) -> bool:
    """Return True when *member* looks like a GitLab bot / access-token user.

    Priority:
    1. Explicit ``bot=True`` from the API  → bot.
    2. Explicit ``bot=False`` from the API → not a bot (trust the API).
    3. ``bot`` field absent or ``None``    → fall back to username pattern.
       GitLab's /members/all endpoint omits the ``bot`` field for access-token
       users, so we detect them by their system-generated username format.
    """
    bot = member.get("bot")
    if bot is True:
        return True
    if bot is False:
        return False
    # bot field absent or None — fall back to username pattern
    username: str = member.get("username") or ""
    return bool(_BOT_USERNAME_RE.match(username))


class ObjectKind(StrEnum):
    PROJECT = "project"
    GROUP = "group"
    ISSUE = "issue"
    MERGE_REQUEST = "merge-request"
    GROUP_WITH_MEMBERS = "group-with-members"
    PROJECT_WITH_MEMBERS = "project-with-members"
    MEMBER = "member"
    FILE = "file"
    PIPELINE = "pipeline"
    JOB = "job"
    FOLDER = "folder"
    TAG = "tag"
    RELEASE = "release"
    BRANCH = "branch"
    DEPLOYMENT = "deployment"
    SKILL = "skill"
    PLUGIN = "plugin"


def parse_file_content(
    content: str,
    file_path: str,
    context: str,
) -> Union[str, dict[str, Any], list[Any]]:
    """
    Attempt to parse a string as JSON or YAML. If both parse attempts fail or the content
    is empty, the function returns the original string.

    :param content:    The raw file content to parse.
    :param file_path:  Optional file path for logging purposes (default: 'unknown').
    :param context:    Optional contextual info for logging purposes (default: 'unknown').
    :return:           A dictionary or list (if parsing was successful),
                       or the original string if parsing fails.
    """
    # Quick check for empty or whitespace-only strings
    if not content.strip():
        logger.debug(
            f"File '{file_path}' in '{context}' is empty; returning raw content."
        )
        return content

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    # 2) Try YAML
    logger.debug(f"Attempting to parse file '{file_path}' in '{context}' as YAML.")
    try:
        parts = [x for x in content.split("\n---\n") if x.strip() != ""]
        documents = []
        for part in parts:
            # prevent oom
            data = deepcopy(safe_load(part))
            if isinstance(data, list):
                documents.extend(data)
            else:
                documents.append(data)

        return documents

    except YAMLError:
        logger.debug(
            f"Failed to parse file '{file_path}' in '{context}' as JSON or YAML. "
            "Returning raw content."
        )
        return content


@dataclass
class SearchQuery:
    """Parsed components of a file search path pattern.

    ``path`` preserves the original pattern so tree-based lookups can glob-match
    against it, while ``keyword``/``filename``/``directory`` back the search API
    query string.
    """

    path: str
    keyword: str
    filename: str
    directory: Optional[str] = None

    def to_query_string(self) -> str:
        """Build the GitLab search query string from components."""
        parts = [self.keyword, f"filename:{self.filename}"]
        if self.directory:
            parts.insert(1, f"path:{self.directory}")
        return " ".join(parts)


def build_search_query(search_path: str) -> SearchQuery:
    """Parse a file path pattern into search query components.

    The query always includes a ``filename:`` modifier so results are filtered
    by file name rather than just file contents.  When a directory component is
    present a ``path:`` modifier is also appended.  Glob characters (``*``) are
    stripped from the keyword because GitLab does not support them there, but
    they are preserved inside the ``filename:`` and ``path:`` modifiers.

    Examples:
        ``readme.md``            -> keyword='readme', filename='readme.md'
        ``src/config/app.json``  -> keyword='app', filename='app.json', directory='src/config'
        ``home/directory/*.txt`` -> keyword='.txt', filename='*.txt', directory='home/directory'
        ``home/*/*.txt``         -> keyword='.txt', filename='*.txt', directory='home/*'
        ``.opencode/plugins/*``  -> keyword='plugins', filename='*', directory='.opencode/plugins'
    """
    if "/" not in search_path:
        keyword = search_path.replace("*", "")
        if not keyword:
            keyword = search_path
        return SearchQuery(path=search_path, keyword=keyword, filename=search_path)

    directory, filename = search_path.rsplit("/", 1)
    keyword = filename.replace("*", "")
    if not keyword:
        # Directory wildcards like `.opencode/plugins/*` need a non-empty keyword.
        keyword = directory.rsplit("/", 1)[-1].replace("*", "") or directory
    return SearchQuery(
        path=search_path, keyword=keyword, filename=filename, directory=directory
    )


def parent_dir(path: str) -> str:
    """The directory containing ``path``: ``a/b`` -> ``"a"``, ``a`` -> ``""`` (the repository root)."""
    return path.rpartition("/")[0]


def ancestor_dirs(path: str) -> set[str]:
    """Return every directory containing ``path``: ``a/b/c.txt`` -> ``{"a", "a/b"}``."""
    parts = path.split("/")[:-1]
    return {"/".join(parts[:depth]) for depth in range(1, len(parts) + 1)}


def is_wildcard_path(path: str) -> bool:
    """Check if a path contains glob wildcard characters."""
    return any(c in path for c in "*?[]")


def tree_match_pattern(query: SearchQuery) -> str:
    """Return the glob matched against repository tree paths for a search query."""
    return f"**/{query.filename}" if query.directory is None else query.path


def changed_files(query: SearchQuery, changed_paths: list[str]) -> list[str]:
    """Changed paths matched by the file selector *query*, like the full tree search."""
    match_pattern = tree_match_pattern(query)
    return [
        path
        for path in changed_paths
        if glob.globmatch(path, match_pattern, flags=PATH_GLOB_FLAGS)
    ]


def changed_folders(path: str, changed_paths: list[str]) -> set[str]:
    """Folders matched by the folder selector *path* that contain a changed path.

    A wildcard *path* is matched as a glob; a concrete *path* matches its direct
    child folders, like the full folder listing.
    """
    prefix = path.rstrip("/")
    is_wildcard = is_wildcard_path(path)

    def is_match(folder: str) -> bool:
        if is_wildcard:
            return glob.globmatch(folder, path, flags=PATH_GLOB_FLAGS)
        return parent_dir(folder) == prefix

    return {
        folder
        for changed_path in changed_paths
        for folder in ancestor_dirs(changed_path)
        if is_match(folder)
    }


def is_bulk_push(event: dict[str, Any]) -> bool:
    """True for a bulk push event: many refs in one push, so GitLab reports no ``ref``."""
    return (event.get("push_data") or {}).get("ref") is None


def is_branch_push_to(event: dict[str, Any], ref: str) -> bool:
    """True when a project event is a push to branch ``ref``."""
    push = event.get("push_data") or {}
    return push.get("ref_type") == "branch" and push.get("ref") == ref


def enrich_resources_with_project(
    resources: list[dict[str, Any]], project_map: dict[str, Any]
) -> list[dict[str, Any]]:
    """
    Enrich resources with their corresponding project data.

    Args:
        resources: List of resources that have a 'project_id' field
        project_map: Dictionary mapping project IDs to project data

    Returns:
        List of resources enriched with '__project' field containing project data.
        Resources without matching projects are included with '__project' set to None.
    """
    enriched_resources = []
    for resource in resources:
        project_id = str(resource["project_id"])
        enriched_resource = {**resource, "__project": project_map.get(project_id)}
        enriched_resources.append(enriched_resource)
    return enriched_resources


class GitlabAccessLevel(IntEnum):
    GUEST = 10
    REPORTER = 20
    DEVELOPER = 30
    MAINTAINER = 40
    OWNER = 50


class GitLabDeploymentStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELED = "canceled"
    BLOCKED = "blocked"
