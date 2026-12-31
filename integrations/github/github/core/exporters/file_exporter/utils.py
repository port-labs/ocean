from __future__ import annotations

import base64
import binascii
from collections import defaultdict
from datetime import datetime
from enum import StrEnum
import json
from pathlib import Path, PurePosixPath
import re
from typing import (
    Any,
    TypedDict,
    TYPE_CHECKING,
)

from port_ocean.core.utils.included_files import resolve_included_file_path
from ruamel.yaml import YAML
from loguru import logger
from wcmatch import glob

from github.core.options import (
    FileSearchOptions,
    ListFileSearchOptions,
)
from github.helpers.utils import GithubClientType, matches_glob_pattern
from github.helpers.pattern_mapping_builder import PatternMappingBuilder

if TYPE_CHECKING:
    from integration import GithubFilePattern

JSON_FILE_SUFFIX = ".json"
YAML_FILE_SUFFIX = (".yaml", ".yml")
MAX_FILE_SIZE = 1024 * 1024  # 1MB limit in bytes
GRAPHQL_MAX_FILE_SIZE = 100_000
FIELD_NAME_PATTERN = re.compile(r"^file_(\d+)$")


class FileObject(TypedDict):
    """Structure for processed file data."""

    organization: str
    content: Any
    repository: dict[str, Any]
    branch: str
    path: str
    name: str
    metadata: dict[str, Any]
    __base_jq: str


def decode_content(content: str, encoding: str) -> str:
    """
    Parse the content of a file.

    Args:
        content: The content to parse
        encoding: The encoding of the content, currently only supports 'base64'

    Returns:
        str: The decoded content

    Raises:
        binascii.Error: If base64 decoding fails
        UnicodeDecodeError: If UTF-8 decoding fails
        ValueError: If an unsupported encoding is provided
    """

    if encoding != "base64":
        raise ValueError(f"Unsupported encoding: {encoding}")

    try:
        decoded_bytes = base64.b64decode(content)
        content_str = decoded_bytes.decode("utf-8")
        return content_str.replace("\x00", "")

    except UnicodeDecodeError as e:
        logger.warning(
            f"Failed to decode content with strict utf-8 decoding: {str(e)}. "
            "Retrying with replacement of invalid characters."
        )
        content_str = decoded_bytes.decode("utf-8", errors="replace")
        return content_str.replace("\x00", "")

    except binascii.Error as e:
        logger.error(f"Failed to decode content: {str(e)}")
        raise


def parse_content(content: str, file_path: str) -> Any:
    """Parse a file based on its extension."""
    try:
        if file_path.endswith(JSON_FILE_SUFFIX):
            return json.loads(content)
        elif file_path.endswith(YAML_FILE_SUFFIX):
            yaml = YAML(typ="safe")
            documents = [doc for doc in yaml.load_all(content) if doc is not None]
            if not documents:
                return content
            return documents if len(documents) > 1 else documents[0]
    except Exception as e:
        logger.error(f"Error parsing file: {e}")

    return content


class FileDiffStatus(StrEnum):
    ADDED = "added"
    REMOVED = "removed"
    RENAMED = "renamed"


def group_files_by_status(
    files: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    deleted_files: list[dict[str, Any]] = []
    updated_files: list[dict[str, Any]] = []

    for file in files:
        if file.get("status") == FileDiffStatus.REMOVED:
            deleted_files.append(file)
        else:
            updated_files.append(file)

    return deleted_files, updated_files


def split_files_by_content_presence(
    files: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return ``(files_with_new_content, files_with_old_content)``.

    New content: not removed (upserts). Old content: not added (deletes).
    """
    files_with_new_content: list[dict[str, Any]] = []
    files_with_old_content: list[dict[str, Any]] = []

    for file in files:
        status = file.get("status")
        if status != FileDiffStatus.REMOVED:
            files_with_new_content.append(file)
        if status != FileDiffStatus.ADDED:
            files_with_old_content.append(file)

    return files_with_new_content, files_with_old_content


def is_matching_file(files: list[dict[str, Any]], filenames: list[str]) -> bool:
    """Check if any file in diff_stat_files matches the specified filenames."""
    filenames_set = set(filenames)

    for file_info in files:
        file_name = Path(file_info["filename"]).name
        if file_name in filenames_set:
            return True

    return False


class FilePatternMappingBuilder(
    PatternMappingBuilder[FileSearchOptions, ListFileSearchOptions]
):
    selector_kind = "file"

    def _search_options(
        self,
        selector: GithubFilePattern,
        org_login: str,
        branch: str,
        repo_obj: dict[str, Any],
    ) -> FileSearchOptions:
        return FileSearchOptions(
            organization=org_login,
            path=selector.path,
            skip_parsing=selector.skip_parsing,
            branch=branch,
        )

    def _list_options(
        self,
        org: str,
        repo: str,
        items: list[FileSearchOptions],
        changed_since: datetime | None,
    ) -> ListFileSearchOptions:
        return ListFileSearchOptions(
            organization=org,
            repo_name=repo,
            files=items,
            changed_since=changed_since,
        )


def file_or_included_files_changed(
    path: str, included_files: list[str], changed_paths: set[str]
) -> bool:
    """Whether the file at ``path`` or one of its ``included_files`` is in ``changed_paths``.

    Included files are resolved next to the file, as the includedFiles enrichment does.
    """
    if path in changed_paths:
        return True
    base_path = str(PurePosixPath(path).parent)
    return any(
        resolve_included_file_path(included, base_path) in changed_paths
        for included in included_files
    )


def match_file_path_against_glob_pattern(path: str, pattern: str) -> bool:
    """
    Match file path against a glob pattern using wcmatch's globmatch.
    Supports ** and other extended glob syntax.
    """
    return matches_glob_pattern(path, pattern, flags=glob.DOTGLOB)


def determine_api_client_type_by_file_size(size: int) -> GithubClientType:
    return (
        GithubClientType.GRAPHQL
        if size <= GRAPHQL_MAX_FILE_SIZE
        else GithubClientType.REST
    )


def glob_base_dir(pattern: str) -> str:
    """Folder prefix before the first wildcard ("skills/" for "skills/**/SKILL.md")."""
    literal = re.split(r"[*?\[{]", pattern, maxsplit=1)[0]
    return literal[: literal.rfind("/") + 1]


def filter_github_tree_entries_by_pattern(
    tree: list[dict[str, Any]], pattern: str
) -> list[dict[str, Any]]:
    """Filter GitHub tree blobs by type and size."""

    matched_files = []

    for entry in tree:
        type_ = entry["type"]
        path = entry["path"]
        size = entry.get("size", 0)

        if (
            type_ == "blob"
            and size <= MAX_FILE_SIZE
            and match_file_path_against_glob_pattern(path, pattern)
        ):
            fetch_method = determine_api_client_type_by_file_size(size)
            matched_files.append(
                {
                    "path": path,
                    "fetch_method": fetch_method,
                    "sha": entry.get("sha"),
                }
            )

    return matched_files


def get_graphql_file_metadata(
    host: str,
    organization: str,
    repo_name: str,
    branch: str,
    file_path: str,
    size: int,
    sha: str | None = None,
) -> dict[str, Any]:
    """
    Get metadata for a file from the GraphQL API.
    """
    url = f"{host}/repos/{organization}/{repo_name}/contents/{file_path}?ref={branch}"

    return {
        "url": url,
        "path": file_path,
        "size": size,
        "sha": sha,
    }


def build_batch_file_query(
    repo_name: str, owner: str, branch: str, file_paths: list[str]
) -> dict[str, Any]:
    """
    Build a GraphQL query to fetch multiple files from a repository.
    """
    objects = "\n".join(f"""
        file_{file_index}: object(expression: "{branch}:{path}") {{
            ... on Blob {{
                text
                byteSize
            }}
        }}
        """ for file_index, path in enumerate(file_paths))

    query = f"""
    query {{
      repository(owner: "{owner}", name: "{repo_name}") {{
        {objects}
      }}
    }}
    """
    return {"query": query}


def get_matching_files(
    files_to_process: list[dict[str, Any]], matching_patterns: list[GithubFilePattern]
) -> list[dict[str, Any]]:
    matching_files = []
    for file_info in files_to_process:
        file_path = file_info["filename"]
        matched_patterns = []

        for pattern in matching_patterns:
            if match_file_path_against_glob_pattern(file_path, pattern.path):
                matched_patterns.append(pattern)

        if matched_patterns:
            file_info["patterns"] = matched_patterns
            matching_files.append(file_info)

    return matching_files


def extract_file_index(field_name: str) -> int | None:
    match = FIELD_NAME_PATTERN.match(field_name)
    if match:
        return int(match.group(1))
    return None


def extract_file_paths_and_metadata(
    files: list[dict[str, Any]],
) -> tuple[list[str], dict[str, bool], dict[str, str | None]]:
    file_paths = []
    file_metadata = {}
    file_shas: dict[str, str | None] = {}

    for file in files:
        file_path = file["file_path"]
        file_paths.append(file_path)
        file_metadata[file_path] = file["skip_parsing"]
        file_shas[file_path] = file.get("sha")

    return file_paths, file_metadata, file_shas


def deep_dict(d: defaultdict[str, Any] | dict[str, Any] | list[Any] | Any) -> Any:
    if isinstance(d, defaultdict):
        return {k: deep_dict(v) for k, v in d.items()}
    return d
