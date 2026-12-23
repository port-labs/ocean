from datetime import datetime
from typing import Any, cast
from collections.abc import AsyncGenerator, Sequence
from urllib.parse import quote
import httpx
from github.core.exporters.abstract_exporter import AbstractGithubExporter
from github.clients.client_factory import create_github_client_for_org
from github.helpers.changed_paths import changed_paths_since
from github.helpers.utils import GithubClientType, IgnoredError, get_repository_metadata
from github.helpers.exceptions import GitHubTreeFetchError
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.core.ocean_types import (
    ASYNC_GENERATOR_RESYNC_TYPE,
    RAW_ITEM,
)
from loguru import logger
from github.core.options import (
    FileContentOptions,
    FileSearchOptions,
    ListFileSearchOptions,
)
from github.clients.http.rest_client import GithubRestClient
from collections import defaultdict

from port_ocean.utils.cache import cache_coroutine_result
from github.core.exporters.file_exporter.utils import (
    build_batch_file_query,
    decode_content,
    extract_file_index,
    extract_file_paths_and_metadata,
    file_or_included_files_changed,
    filter_github_tree_entries_by_pattern,
    get_graphql_file_metadata,
    glob_base_dir,
)
from github.core.exporters.file_exporter.file_processor import (
    FileProcessor,
    FileResponseValidator,
)


class RestFileExporter(AbstractGithubExporter[GithubRestClient]):
    _IGNORED_ERRORS = [
        IgnoredError(status=404, message="Resource not found at endpoint"),
        IgnoredError(status=409, message="empty repository"),
    ]

    def __init__(
        self, *args: Any, included_files: Sequence[str] = (), **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        self.file_processor = FileProcessor(self)
        # The selector's includedFiles: a file also counts as changed when one of them did.
        self.included_files = list(included_files)

    async def get_resource[ExporterOptionsT: FileContentOptions](
        self, options: ExporterOptionsT
    ) -> RAW_ITEM | None:
        """
        Fetch the content of a file from a repository using the Contents API.
        """
        organization = options["organization"]
        repo_name = options["repo_name"]
        file_path = options["file_path"]
        branch = options.get("branch")

        resource = f"{self.client.base_url}/repos/{organization}/{repo_name}/contents/{quote(file_path)}"
        logger.info(
            f"Fetching file: {file_path} from {repo_name}@{branch} from {organization}"
        )

        response = await self.client.send_api_request(resource, params={"ref": branch})
        if not response:
            logger.warning(
                f"File {file_path} not found in {repo_name}@{branch} from {organization}"
            )
            return None

        validator = FileResponseValidator(
            file_path=file_path,
            organization=organization,
            repo_name=repo_name,
            branch=str(branch),
        )
        if error := validator.validate(response):
            logger.warning(error)
            return {**response, "content": None}

        content = decode_content(response["content"], response["encoding"])
        logger.debug(
            f"Successfully decoded file {file_path} ({response['size']} bytes) from {organization}/{repo_name} and branch {branch}"
        )

        return {**response, "content": content}

    async def get_paginated_resources[ExporterOptionsT: list[ListFileSearchOptions]](
        self, options: ExporterOptionsT
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        """Search for files across repositories and fetch their content.

        A repository's ``changed_since`` limits it to files changed since then.
        """

        graphql_files = []
        rest_files = []
        fetch_errors = []
        unread_files: list[str] = []

        for repo_options in options:
            data = dict(repo_options)
            repo_name = cast(str, data["repo_name"])
            files = cast(list[FileSearchOptions], data["files"])

            logger.debug(
                f"Processing repository {repo_name} with {len(files)} file patterns"
            )

            try:
                gql, rest = await self.collect_matched_files(
                    repo_name, files, repo_options.get("changed_since")
                )
                graphql_files.extend(gql)
                rest_files.extend(rest)
            except GitHubTreeFetchError as e:
                logger.warning(f"Skipping {repo_name}: {e}")
                fetch_errors.append(e)
                continue

        logger.info(f"Processing {len(graphql_files)} GraphQL files")
        async for result in self.process_graphql_files(
            graphql_files, unread_files=unread_files
        ):
            yield result

        logger.info(f"Processing {len(rest_files)} REST API files")
        async for result in self.process_rest_api_files(
            rest_files, unread_files=unread_files
        ):
            yield result

        if fetch_errors or unread_files:
            raise OceanAbortException(
                f"Could not read {len(fetch_errors)} "
                f"repositor{'y' if len(fetch_errors) == 1 else 'ies'} and "
                f"{len(unread_files)} file{'' if len(unread_files) == 1 else 's'} "
                f"listed in their trees"
                f"{': ' + ', '.join(unread_files[:5]) if unread_files else ''}. "
                "Kind marked as synced with issues, entities preserved."
            ) from (fetch_errors[0] if fetch_errors else None)

    async def collect_matched_files(
        self,
        repo_name: str,
        file_patterns: list[FileSearchOptions],
        changed_since: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        graphql_files = []
        rest_files = []

        for spec in file_patterns:
            pattern = spec["path"]
            skip_parsing = spec["skip_parsing"]
            organization = spec["organization"]

            repo_obj = await get_repository_metadata(
                self.client, organization, repo_name
            )
            if not repo_obj:
                logger.warning(
                    f"Repository {repo_name} not found in {organization}, skipping pattern '{pattern}'"
                )
                continue

            branch = spec.get("branch") or repo_obj["default_branch"]

            logger.debug(
                f"Processing pattern '{pattern}' on branch '{branch}' for {repo_name} from {organization}"
            )
            matched = await self._match_files(
                organization, repo_name, branch, pattern, changed_since
            )

            logger.info(
                f"Matched {len(matched)} files in {repo_name} with pattern '{pattern}' from {organization}"
            )

            for match in matched:
                path = match["path"]
                fetch_method = match["fetch_method"]

                file_info = {
                    "organization": organization,
                    "repo_name": repo_name,
                    "file_path": path,
                    "skip_parsing": skip_parsing,
                    "branch": branch,
                    "sha": match.get("sha"),
                }

                logger.debug(
                    f"File {path} will be fetched via {fetch_method} from {organization}"
                )

                if fetch_method == GithubClientType.GRAPHQL:
                    graphql_files.append(file_info)
                else:
                    rest_files.append(file_info)

        return graphql_files, rest_files

    async def _match_files(
        self,
        organization: str,
        repo_name: str,
        branch: str,
        pattern: str,
        changed_since: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Tree entries matching ``pattern``, limited to files changed since ``changed_since``.

        A file counts as changed when its own path changed or one of its
        ``included_files`` did.

        When the changed paths are unknown (no ``changed_since``, or changes that
        can't be trusted), every matching file in the tree is returned.
        """
        changed_paths = await changed_paths_since(
            self.client, organization, repo_name, branch, changed_since
        )
        # The tree gives each file's size (fetch method) and sha.
        tree, truncated = await self.get_tree_recursive(organization, repo_name, branch)
        if truncated and (prefix := glob_base_dir(pattern)):
            folder_tree, _ = await self.get_folder_tree(
                organization, repo_name, branch, prefix
            )
            listed = {entry["path"] for entry in tree}
            missing = [entry for entry in folder_tree if entry["path"] not in listed]
            logger.info(
                f"Tree of {organization}/{repo_name}@{branch} was truncated; "
                f"the {prefix} folder listing added {len(missing)} entries for pattern '{pattern}'"
            )
            tree = tree + missing
        matched = filter_github_tree_entries_by_pattern(tree, pattern)
        if changed_paths is None:
            return matched
        changed = set(changed_paths)
        return [match for match in matched if self._changed(match["path"], changed)]

    def _changed(self, path: str, changed_paths: set[str]) -> bool:
        """Whether the file at ``path`` must be re-read for these changed paths."""
        return file_or_included_files_changed(path, self.included_files, changed_paths)

    async def process_rest_api_files(
        self,
        files: list[dict[str, Any]],
        unread_files: list[str] | None = None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        batch_files = []
        for file_entry in files:
            organization = file_entry["organization"]
            repo_name = file_entry["repo_name"]
            file_path = file_entry["file_path"]
            skip_parsing = file_entry["skip_parsing"]
            branch = file_entry["branch"]

            file_data = await self.get_resource(
                FileContentOptions(
                    organization=organization,
                    repo_name=repo_name,
                    file_path=file_path,
                    branch=branch,
                )
            )

            if not file_data:
                logger.warning(f"File {file_path} not found from {organization}")
                if unread_files is not None:
                    unread_files.append(f"{organization}/{repo_name}/{file_path}")
                continue

            decoded_content = file_data.pop("content", None)
            if decoded_content is None:
                logger.warning(f"File {file_path} has no content from {organization}")
                continue

            repository = await get_repository_metadata(
                self.client, organization, repo_name
            )
            if not repository:
                logger.warning(
                    f"Repository {repo_name} not found in {organization}, skipping file {file_path}"
                )
                continue

            file_obj = await self.file_processor.process_file(
                organization=organization,
                content=decoded_content,
                repository=repository,
                file_path=file_path,
                skip_parsing=skip_parsing,
                branch=branch,
                metadata=file_data,
            )

            batch_files.append(dict(file_obj))
            logger.debug(
                f"Successfully processed REST file: {file_path} from {organization}"
            )

        yield batch_files

    async def process_graphql_files(
        self,
        files: list[dict[str, Any]],
        unread_files: list[str] | None = None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for batch_result in self.process_files_in_batches(
            files, unread_files=unread_files
        ):
            organization = batch_result["organization"]
            repo_name = batch_result["repo"]
            branch = batch_result["branch"]
            retrieved_files = batch_result["file_data"]["repository"]
            repository_metadata = await get_repository_metadata(
                self.client, organization, repo_name
            )
            if not repository_metadata:
                logger.warning(
                    f"Repository {repo_name} not found in {organization}, skipping GraphQL batch"
                )
                continue

            logger.debug(
                f"Retrieved {len(retrieved_files)} files from GraphQL batch from {organization}"
            )

            file_paths, file_metadata, file_shas = extract_file_paths_and_metadata(
                batch_result["batch_files"]
            )

            batch_files = await self._process_retrieved_graphql_files(
                organization,
                retrieved_files,
                file_paths,
                file_metadata,
                file_shas,
                repository_metadata,
                repo_name,
                branch,
                unread_files,
            )

            yield batch_files

    async def process_files_in_batches(
        self,
        matched_file_entries: list[dict[str, Any]],
        batch_size: int = 7,
        unread_files: list[str] | None = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        # Using batch_size = 7 to balance throughput and response size.
        # Each file blob can be up to 100KB; 7 files keeps payloads safely under ~700KB,
        # reducing risk of GraphQL timeouts while improving efficiency over smaller batches.

        grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
        for entry in matched_file_entries:
            key = (entry["organization"], entry["repo_name"], entry["branch"])
            grouped[key].append(entry)

        for (organization, repo_name, branch), entries in grouped.items():
            client = await create_github_client_for_org(
                organization, GithubClientType.GRAPHQL
            )
            for i in range(0, len(entries), batch_size):
                batch_files = entries[i : i + batch_size]
                logger.debug(
                    f"Processing batch of {len(batch_files)} files for {repo_name}@{branch}"
                )

                batch_file_paths = [entry["file_path"] for entry in batch_files]

                query_payload = build_batch_file_query(
                    repo_name, organization, branch, batch_file_paths
                )

                response = await client.send_api_request(
                    client.base_url, method="POST", json_data=query_payload
                )
                response_data = response.get("data")
                if not response or not response_data:
                    logger.warning(
                        f"No data returned for file batch in {repo_name}@{branch} from {organization}"
                    )
                    if unread_files is not None:
                        unread_files.extend(
                            f"{organization}/{repo_name}/{path}"
                            for path in batch_file_paths
                        )
                    continue

                logger.info(
                    f"Fetched {len(batch_files)} files from {repo_name}:{branch} from {organization}"
                )

                yield {
                    "organization": organization,
                    "repo": repo_name,
                    "branch": branch,
                    "file_data": response_data,
                    "batch_files": batch_files,
                }

    async def _process_retrieved_graphql_files(
        self,
        organization: str,
        retrieved_files: dict[str, Any],
        file_paths: list[str],
        file_metadata: dict[str, bool],
        file_shas: dict[str, str | None],
        repository_metadata: dict[str, Any],
        repo_name: str,
        branch: str,
        unread_files: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        batch_files = []

        for field_name, file_data in retrieved_files.items():
            file_index = extract_file_index(field_name)

            if file_index is None or file_index >= len(file_paths):
                logger.warning(
                    f"Unexpected field name format: '{field_name}' in {repo_name}@{branch} from {organization}"
                )
                continue

            file_path = file_paths[file_index]

            if file_data is None:
                logger.warning(f"File data for {file_path} is null from {organization}")
                if unread_files is not None:
                    unread_files.append(f"{organization}/{repo_name}/{file_path}")
                continue

            content = file_data["text"]
            size = file_data.get("byteSize", 0)
            skip_parsing = file_metadata.get(file_path, False)

            if content is None:
                logger.warning(f"File {file_path} has no content from {organization}")
                continue

            file_obj = await self.file_processor.process_file(
                organization=organization,
                content=content,
                repository=repository_metadata,
                file_path=file_path,
                skip_parsing=skip_parsing,
                branch=branch,
                metadata=get_graphql_file_metadata(
                    self.client.base_url,
                    organization,
                    repo_name,
                    branch,
                    file_path,
                    size,
                    sha=file_shas.get(file_path),
                ),
            )

            batch_files.append(dict(file_obj))

        return batch_files

    async def fetch_commit_diff(
        self, organization: str, repo_name: str, before_sha: str, after_sha: str
    ) -> dict[str, Any]:
        """
        Fetch the commit comparison data from GitHub API.
        """

        resource = f"{self.client.base_url}/repos/{organization}/{repo_name}/compare/{before_sha}...{after_sha}"
        response = await self.client.send_api_request(resource)
        if not response:
            logger.warning(
                f"No commit diff found for {before_sha}...{after_sha} in {repo_name} from {organization}"
            )
            return {"files": []}

        logger.info(
            f"Found {len(response['files'])} files in commit diff from {organization}"
        )

        return response

    async def get_folder_tree(
        self, organization: str, repo_name: str, ref: str, prefix: str
    ) -> tuple[list[dict[str, Any]], bool]:
        """A folder's own recursive tree, with repo-relative paths.

        Used when GitHub truncates the whole-repo tree: a single folder is
        usually well below the limit, so its listing is complete. The trees API
        resolves `<ref>:<folder>` to the folder's tree.
        """
        folder = quote(prefix.rstrip("/"), safe="/")
        folder_tree, truncated = await self.get_tree_recursive(
            organization, repo_name, f"{ref}:{folder}"
        )
        if truncated:
            logger.warning(
                f"GitHub truncated the tree of {organization}/{repo_name}@{ref}:"
                f"{prefix}; some files in it are missing"
            )
        return [
            {**entry, "path": f"{prefix}{entry['path']}"} for entry in folder_tree
        ], truncated

    @cache_coroutine_result()
    async def get_tree_recursive(
        self, organization: str, repo: str, branch: str
    ) -> tuple[list[dict[str, Any]], bool]:
        """Retrieve the recursive tree and whether GitHub truncated the response.

        Primary source for file kinds: 403 must raise GitHubTreeFetchError
        (synced-with-issues) so reconciliation does not treat the failure as an
        empty catalog. 404/409 are ignored so missing repos/branches skip
        without aborting the kind. Other HTTP errors abort the kind.
        """
        tree_url = f"{self.client.base_url}/repos/{organization}/{repo}/git/trees/{branch}?recursive=1"
        try:
            response = await self.client.send_api_request(
                tree_url,
                ignored_errors=self._IGNORED_ERRORS,
                ignore_default_errors=False,
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 403:
                raise GitHubTreeFetchError(
                    f"Tree fetch failed for {organization}/{repo}@{branch}: "
                    f"GitHub API returned {e.response.status_code}. "
                    f"Entities will be preserved until next successful resync."
                ) from e
            logger.error(
                f"Tree fetch returned {e.response.status_code} for "
                f"{organization}/{repo}@{branch}, aborting resync"
            )
            raise

        if not response:
            logger.warning(
                f"Did not retrieve tree from {repo}@{branch} from {organization}"
            )
            return [], False

        truncated = bool(response.get("truncated"))
        if truncated:
            logger.warning(
                "Git tree was truncated by GitHub; file/plugin detection may be incomplete"
            )

        tree_items = response["tree"]
        logger.info(
            f"Retrieved tree for {repo}@{branch}: {len(tree_items)} items from {organization}"
        )
        return tree_items, truncated
