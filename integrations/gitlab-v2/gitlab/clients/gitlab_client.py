import asyncio
from functools import partial
from typing import TYPE_CHECKING, Any, cast
from collections.abc import AsyncIterator, Callable, Awaitable, Sequence

import anyio
import httpx
from loguru import logger
from pydantic.v1 import BaseModel
from port_ocean.utils.async_iterators import (
    semaphore_async_iterator,
    stream_async_iterators_tasks,
)
from port_ocean.utils.cache import cache_iterator_result
from urllib.parse import quote
from wcmatch import glob

from gitlab.helpers.merge_request_checks import (
    BLOCKING_JOB_STATUSES,
    ChecksStatus,
    GitlabPipelineJob,
    attach_checks_summary,
    parse_head_pipeline,
    should_fetch_head_detail_on_resync,
)
from gitlab.helpers.merge_request_comments import (
    GitlabMergeRequestNote,
    normalize_merge_request_note,
    should_include_merge_request_note_in_comments,
)
from gitlab.helpers.merge_request_commits import normalize_merge_request_commit
from gitlab.helpers.merge_request_review import (
    GitlabMergeRequestApprovals,
    GitlabMergeRequestDiffVersion,
    MergeRequestChangeRequests,
    MergeRequestReviewSummary,
    ReviewStatus,
    head_pushed_at,
)
from gitlab.helpers.utils import (
    PATH_GLOB_FLAGS,
    build_search_query,
    is_wildcard_path,
    parse_file_content,
    SearchQuery,
    is_bot_member,
    tree_match_pattern,
)

from gitlab.clients.rate_limiter.utils import RateLimitInfo
from gitlab.clients.probe_models import ProbeGroup, ProbeProject
from gitlab.clients.rest_client import RestClient

if TYPE_CHECKING:
    from integration import GitlabMergeRequestSelector


class AwardEmoji(BaseModel):
    id: int
    name: str


PARSEABLE_EXTENSIONS = (".json", ".yaml", ".yml")

MergeRequestEnrichmentFetchResult = list[dict[str, Any]] | BaseException


def _apply_merge_request_commits_enrichment(
    merge_request: dict[str, Any],
    result: MergeRequestEnrichmentFetchResult,
    *,
    project_id: Any,
    iid: Any,
    coding_agent_logins: frozenset[str],
) -> None:
    if not isinstance(result, list):
        logger.warning(
            f"commits enrichment failed for merge request "
            f"{project_id}!{iid}: {result}"
        )
        merge_request["__commits"] = None
        return
    merge_request["__commits"] = [
        normalize_merge_request_commit(commit, coding_agent_logins=coding_agent_logins)
        for commit in result
    ]


def _apply_merge_request_notes_enrichment(
    merge_request: dict[str, Any],
    result: MergeRequestEnrichmentFetchResult,
    *,
    project_id: Any,
    iid: Any,
    coding_agent_logins: frozenset[str],
) -> None:
    if not isinstance(result, list):
        logger.warning(
            f"notes enrichment failed for merge request "
            f"{project_id}!{iid}: {result}"
        )
        return

    merge_request["__notes"] = result
    comments: list[dict[str, Any]] = []
    for note in result:
        parsed = GitlabMergeRequestNote.from_mapping(note)
        if should_include_merge_request_note_in_comments(parsed):
            comments.append(
                normalize_merge_request_note(
                    parsed,
                    merge_request,
                    coding_agent_logins=coding_agent_logins,
                )
            )
    merge_request["__comments"] = comments


def _member_row_for_port(member: dict[str, Any], context: str) -> dict[str, Any] | None:
    """Build the Port-facing member dict, or None if the API row is incomplete."""
    if not all(
        k in member and member[k] is not None
        for k in ("id", "username", "name", "access_level")
    ):
        logger.warning(
            f"Skipping malformed GitLab member ({context}): "
            f"id={member.get('id')!r}, username={member.get('username')!r}"
        )
        return None
    return {
        "email": member.get("email"),
        "username": member["username"],
        "name": member["name"],
        "access_level": member["access_level"],
        "id": member["id"],
    }


def _is_personal_namespace_project(project: dict[str, Any]) -> bool:
    return project.get("namespace", {}).get("kind") == "user"


def _literal_tree_prefix(path: str) -> str:
    """Return the fixed directory prefix before the first glob segment.

    Examples:
        ``.cursor/skills/**/SKILL.md`` -> ``.cursor/skills``
        ``**/SKILL.md`` -> ``""`` (whole repository)
        ``skills/**/SKILL.md`` -> ``skills``
    """
    parts: list[str] = []
    for part in path.strip("/").split("/"):
        if is_wildcard_path(part):
            break
        if part:
            parts.append(part)
    return "/".join(parts)


def _repository_tree_params(path: str) -> tuple[str, bool]:
    """Map a concrete path or glob to GitLab ``repository/tree`` (path, recursive).

    Wildcard patterns recurse under their literal prefix instead of always walking
    the whole repository. Concrete paths list that directory non-recursively.
    """
    if not is_wildcard_path(path):
        return path, False
    return _literal_tree_prefix(path), True


def _minimize_tree_roots(roots: set[str]) -> list[str]:
    """Drop roots already covered by a parent root (empty root covers everything)."""
    if "" in roots:
        return [""]
    ordered = sorted(roots, key=lambda root: (root.count("/"), len(root), root))
    kept: list[str] = []
    for root in ordered:
        if any(root == parent or root.startswith(f"{parent}/") for parent in kept):
            continue
        kept.append(root)
    return kept


async def _as_project(project: dict[str, Any]) -> dict[str, Any]:
    return project


class GitLabClient:
    DEFAULT_PARAMS: dict[str, Any] = {
        "all_available": True,  # Fetch all resources accessible to the user
    }

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        centralized_rate_limit: bool = True,
    ) -> None:
        self.rest = RestClient(
            base_url,
            token,
            endpoint="api/v4",
            centralized_rate_limit=centralized_rate_limit,
        )
        # Groups where Advanced Search (search_type=advanced) returned 400.
        # Avoid re-trying that path for every file pattern in the same process.
        self._groups_without_advanced_search: set[str] = set()

    async def list_member_groups(self) -> list[ProbeGroup]:
        """The groups the token is a member of, every page. Empty for a token that has
        no group access (for example a project access token). ``all_available`` is
        sent as ``false`` on purpose: ``true`` asks GitLab to consider every group
        visible to the token and can answer 500 on gitlab.com, and an administrator's
        default is ``true``, which would list every group on the instance. Never
        retried; raises on every error status.
        Docs: https://docs.gitlab.com/api/groups/#list-groups
        """
        groups: list[ProbeGroup] = []
        page = 1
        while True:
            batch = await self.rest.send_probe_request(
                "groups",
                params={
                    "all_available": False,
                    "per_page": RestClient.DEFAULT_PAGE_SIZE,
                    "page": page,
                },
            )
            groups.extend(ProbeGroup.parse_obj(group) for group in batch)
            if len(batch) < RestClient.DEFAULT_PAGE_SIZE:
                return groups
            page += 1

    async def list_member_projects_sample(
        self, min_access_level: int
    ) -> list[ProbeProject]:
        """One project the token is a member of where its role is at least
        *min_access_level*, wherever the project lives (a group, or the user's own
        namespace). Never retried; raises on every error status.
        Docs: https://docs.gitlab.com/api/projects/#list-all-projects
        """
        projects = await self.rest.send_probe_request(
            "projects",
            params={
                "membership": True,
                "min_access_level": min_access_level,
                "per_page": 1,
            },
        )
        return [ProbeProject.parse_obj(project) for project in projects]

    async def list_group_projects_sample(
        self, group_id: int | str, min_access_level: int
    ) -> list[ProbeProject]:
        """One project of the group (subgroups included) where the token's member role
        is at least *min_access_level* (10 Guest, 20 Reporter, 30 Developer,
        40 Maintainer, 50 Owner). The project carries its ``*_access_level`` fields.
        ``with_shared`` is false because GitLab defaults it to true, which can return
        a project shared in from another group. Never retried; raises on every error
        status.
        Docs: https://docs.gitlab.com/api/groups/#list-projects
        """
        projects = await self.rest.send_probe_request(
            f"groups/{group_id}/projects",
            params={
                "include_subgroups": True,
                "with_shared": False,
                "min_access_level": min_access_level,
                "per_page": 1,
            },
        )
        return [ProbeProject.parse_obj(project) for project in projects]

    async def list_group_members_sample(
        self, group_id: int | str
    ) -> list[dict[str, Any]]:
        """One member of the group: proves the members list is readable. Never
        retried; raises on every error status.
        Docs: https://docs.gitlab.com/api/group_members/
        """
        return await self.rest.send_probe_request(
            f"groups/{group_id}/members", params={"per_page": 1}
        )

    async def list_group_issues_sample(
        self, group_id: int | str
    ) -> list[dict[str, Any]]:
        """One issue of the group: proves the group issues are readable. Never
        retried; raises on every error status.
        Docs: https://docs.gitlab.com/api/issues/#list-group-issues
        """
        return await self.rest.send_probe_request(
            f"groups/{group_id}/issues", params={"per_page": 1}
        )

    async def list_group_merge_requests_sample(
        self, group_id: int | str
    ) -> list[dict[str, Any]]:
        """One merge request of the group: proves the group merge requests are
        readable. Never retried; raises on every error status.
        Docs: https://docs.gitlab.com/api/merge_requests/#list-group-merge-requests
        """
        return await self.rest.send_probe_request(
            f"groups/{group_id}/merge_requests", params={"per_page": 1}
        )

    async def get_personal_namespace_projects(
        self,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch projects in the authenticated user's personal namespace.

        Uses the projects API with owned=true so fine-grained tokens do not need
        the User: Read scope required by GET /user and GET /users/:id/projects.
        Group-namespace projects are excluded via namespace.kind filtering.
        """
        params = {**self.DEFAULT_PARAMS, "owned": True}
        async for batch in self.rest.get_paginated_resource("projects", params=params):
            if personal_projects := list(filter(_is_personal_namespace_project, batch)):
                logger.info(
                    f"Received batch with {len(personal_projects)} personal namespace project(s)"
                )
                yield personal_projects

    async def get_tag(self, project_id: int, tag_name: str) -> dict[str, Any]:
        return await self.rest.send_api_request(
            "GET", f"projects/{project_id}/repository/tags/{tag_name}"
        )

    async def compare_repository(
        self,
        project_path: str | int,
        from_sha: str,
        to_sha: str,
    ) -> dict[str, Any]:
        """Compare two refs and return the GitLab compare payload (including diffs)."""
        encoded_path = quote(str(project_path), safe="")
        return await self.rest.send_api_request(
            "GET",
            f"projects/{encoded_path}/repository/compare",
            params={"from": from_sha, "to": to_sha},
        )

    async def get_project(
        self,
        project_path: str | int,
        include_languages: bool = False,
        search_queries: list[dict[str, Any]] | None = None,
        included_files: list[str] | None = None,
    ) -> dict[str, Any]:
        encoded_path = quote(str(project_path), safe="")
        project = await self.rest.send_api_request("GET", f"projects/{encoded_path}")
        if include_languages:
            project = await self._enrich_project_with_languages(project)
        if search_queries:
            project = await self._enrich_project_with_search_queries(
                project, search_queries
            )
        if included_files:
            from gitlab.enrichments.included_files import (
                IncludedFilesEnricher,
                ProjectIncludedFilesStrategy,
            )

            enricher = IncludedFilesEnricher(
                client=self,
                strategy=ProjectIncludedFilesStrategy(included_files=included_files),
            )
            project = (await enricher.enrich_batch([project]))[0]
        return project

    async def get_group(self, group_id: int) -> dict[str, Any]:
        return await self.rest.send_api_request("GET", f"groups/{group_id}")

    async def get_merge_request(
        self,
        project_id: int,
        merge_request_id: int,
        *,
        selector: "GitlabMergeRequestSelector",
    ) -> dict[str, Any]:
        merge_request = await self.rest.send_api_request(
            "GET", f"projects/{project_id}/merge_requests/{merge_request_id}"
        )
        if not merge_request:
            return merge_request

        if not selector.needs_enrichment:
            attach_checks_summary(merge_request)
            return merge_request

        enriched = await self.enrich_merge_requests(
            [merge_request],
            selector=selector,
            max_concurrent=1,
            resync=False,
        )
        return enriched[0] if enriched else merge_request

    async def _merge_head_detail_from_api(
        self,
        merge_request: dict[str, Any],
        project_id: int,
        iid: int,
    ) -> None:
        detail = await self.rest.send_api_request(
            "GET", f"projects/{project_id}/merge_requests/{iid}"
        )
        if not isinstance(detail, dict):
            return
        if "head_pipeline" in detail:
            merge_request["head_pipeline"] = detail["head_pipeline"]

    async def get_pipeline_jobs_and_bridges(
        self, project_id: str | int, pipeline_id: str | int
    ) -> list[GitlabPipelineJob]:
        """Return the latest attempt of every job and bridge in a pipeline.

        Bridges (trigger jobs) are listed separately from jobs, so both are needed to
        name a failing or pending downstream pipeline. Jobs are filtered by ``scope``
        to the statuses that can block the pipeline; the ``bridges`` route does not
        document ``scope``, so bridges are listed unfiltered.
        """

        async def collect(
            resource: str, params: dict[str, Any] | None = None
        ) -> list[GitlabPipelineJob]:
            items: list[GitlabPipelineJob] = []
            async for batch in self.rest.get_paginated_project_resource(
                str(project_id), f"pipelines/{pipeline_id}/{resource}", params=params
            ):
                items.extend(GitlabPipelineJob.parse_obj(item) for item in batch)
            return items

        jobs, bridges = await asyncio.gather(
            collect("jobs", {"scope[]": BLOCKING_JOB_STATUSES}),
            collect("bridges"),
            return_exceptions=True,
        )
        if isinstance(jobs, BaseException):
            raise jobs
        if isinstance(bridges, BaseException):
            logger.warning(
                f"Fetching bridges of pipeline {pipeline_id} in project {project_id} "
                f"failed, using its jobs only: {bridges}"
            )
            return jobs
        return jobs + bridges

    async def _get_head_checks_jobs(
        self,
        merge_request: dict[str, Any],
        project_id: int,
        iid: int,
        *,
        selector: "GitlabMergeRequestSelector",
        resync: bool,
    ) -> list[GitlabPipelineJob] | None:
        """Attach ``head_pipeline`` on resync, then fetch its jobs when it is failing or pending."""
        if resync and should_fetch_head_detail_on_resync(merge_request, selector):
            try:
                await self._merge_head_detail_from_api(merge_request, project_id, iid)
            except Exception as e:
                logger.warning(
                    f"Head pipeline enrichment failed for merge request "
                    f"{project_id}!{iid}: {e}"
                )
        return await self._get_head_pipeline_jobs(merge_request, project_id, iid)

    async def _get_head_pipeline_jobs(
        self, merge_request: dict[str, Any], project_id: int, iid: int
    ) -> list[GitlabPipelineJob] | None:
        """Jobs of a failing or pending head pipeline; ``None`` when not needed or the fetch fails."""
        pipeline = parse_head_pipeline(merge_request)
        if pipeline is None or pipeline.checks_status not in (
            ChecksStatus.FAILURE,
            ChecksStatus.PENDING,
        ):
            return None
        # A fork merge request's pipeline can run in another project than the MR's.
        try:
            return await self.get_pipeline_jobs_and_bridges(
                pipeline.project_id, pipeline.id
            )
        except Exception as e:
            logger.warning(
                f"Head pipeline jobs enrichment failed for merge request "
                f"{project_id}!{iid} (pipeline {pipeline.id}): {e}"
            )
            return None

    async def get_merge_request_commits(
        self, project_id: str | int, merge_request_iid: str | int
    ) -> list[dict[str, Any]]:
        """Return all commits on a merge request, paginating fully."""
        encoded_iid = quote(str(merge_request_iid), safe="")
        commits: list[dict[str, Any]] = []
        async for batch in self.rest.get_paginated_project_resource(
            str(project_id),
            f"merge_requests/{encoded_iid}/commits",
        ):
            commits.extend(batch)
        return commits

    async def get_merge_request_notes(
        self, project_id: str | int, merge_request_iid: str | int
    ) -> list[dict[str, Any]]:
        """Return all notes on a merge request, paginating fully in created-at order."""
        encoded_iid = quote(str(merge_request_iid), safe="")
        notes: list[dict[str, Any]] = []
        async for batch in self.rest.get_paginated_project_resource(
            str(project_id),
            f"merge_requests/{encoded_iid}/notes",
            params={"sort": "asc", "order_by": "created_at"},
        ):
            notes.extend(batch)
        return notes

    async def get_merge_request_approvals(
        self, project_id: str | int, merge_request_iid: str | int
    ) -> GitlabMergeRequestApprovals | None:
        """Return the approval state of a merge request; ``None`` when inaccessible."""
        encoded_project = quote(str(project_id), safe="")
        encoded_iid = quote(str(merge_request_iid), safe="")
        response = await self.rest.send_api_request(
            "GET",
            f"projects/{encoded_project}/merge_requests/{encoded_iid}/approvals",
        )
        if not response:
            return None
        return GitlabMergeRequestApprovals.parse_obj(response)

    async def get_open_merge_requests_for_source_branch(
        self, project_id: str | int, source_branch: str
    ) -> list[dict[str, Any]]:
        """Return the open merge requests of a project whose source branch is ``source_branch``."""
        merge_requests: list[dict[str, Any]] = []
        async for batch in self.rest.get_paginated_project_resource(
            str(project_id),
            "merge_requests",
            params={"state": "opened", "source_branch": source_branch},
        ):
            merge_requests.extend(batch)
        return merge_requests

    async def get_merge_request_diff_versions(
        self, project_id: str | int, merge_request_iid: str | int
    ) -> list[GitlabMergeRequestDiffVersion]:
        """Return every diff version (one per push) of a merge request."""
        encoded_iid = quote(str(merge_request_iid), safe="")
        versions: list[GitlabMergeRequestDiffVersion] = []
        async for batch in self.rest.get_paginated_project_resource(
            str(project_id), f"merge_requests/{encoded_iid}/versions"
        ):
            versions.extend(
                GitlabMergeRequestDiffVersion.parse_obj(item) for item in batch
            )
        return versions

    async def get_issue(self, project_id: int, issue_id: int) -> dict[str, Any]:
        return await self.rest.send_api_request(
            "GET", f"projects/{project_id}/issues/{issue_id}"
        )

    async def get_pipeline(self, project_id: int, pipeline_id: int) -> dict[str, Any]:
        return await self.rest.send_api_request(
            "GET", f"projects/{project_id}/pipelines/{pipeline_id}"
        )

    async def get_job(self, project_id: int, job_id: int) -> dict[str, Any]:
        return await self.rest.send_api_request(
            "GET", f"projects/{project_id}/jobs/{job_id}"
        )

    async def get_group_member(
        self, group_id: int, member_id: int, include_inherited_members: bool = False
    ) -> dict[str, Any]:
        members_api = "members/all" if include_inherited_members else "members"
        return await self.rest.send_api_request(
            "GET", f"groups/{group_id}/{members_api}/{member_id}"
        )

    async def get_projects(
        self,
        params: dict[str, Any] | None = None,
        max_concurrent: int = 10,
        include_languages: bool = False,
        search_queries: list[dict[str, Any]] | None = None,
        included_files: list[str] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch all projects accessible to the user.

        The ``GET /projects`` listing is cached (GitHub-style parent cache).
        Languages, search queries, and included files are applied after the
        cache so kinds that only need the project list still reuse it.

        Args:
            params: Optional parameters to pass to the GitLab API (e.g., min_access_level)
            max_concurrent: Maximum number of concurrent requests
            include_languages: Whether to enrich projects with language information
            search_queries: Optional list of search queries to execute for each project
            included_files: List of file paths to fetch and attach to each project
        """
        async for projects_batch in self._fetch_projects(params=params):
            enriched_batch = projects_batch

            if include_languages:
                enriched_batch = await self._enrich_batch(
                    enriched_batch, self._enrich_project_with_languages, max_concurrent
                )

            if search_queries:
                enriched_batch = await self._enrich_batch(
                    enriched_batch,
                    lambda project: self._enrich_project_with_search_queries(
                        project, search_queries
                    ),
                    max_concurrent,
                )

            if included_files:
                from gitlab.enrichments.included_files import (
                    IncludedFilesEnricher,
                    ProjectIncludedFilesStrategy,
                )

                enricher = IncludedFilesEnricher(
                    client=self,
                    strategy=ProjectIncludedFilesStrategy(
                        included_files=included_files
                    ),
                )
                enriched_batch = await enricher.enrich_batch(enriched_batch)

            if enriched_batch:
                yield enriched_batch

    @cache_iterator_result()
    async def _fetch_projects(
        self,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Cached ``GET /projects`` pages (no per-kind enrichment)."""
        request_params = {**self.DEFAULT_PARAMS}
        if params:
            request_params.update(params)

        async for projects_batch in self.rest.get_paginated_resource(
            "projects", params=request_params
        ):
            logger.info(f"Received batch with {len(projects_batch)} projects")
            # Exclude projects that are pending deletion — their `project_destroy`
            # webhook only fires after the grace period (7 days on paid GitLab.com
            # tiers), so they would otherwise linger in Port until then.
            active_batch = [
                p for p in projects_batch if not p.get("marked_for_deletion_at")
            ]
            if len(active_batch) < len(projects_batch):
                logger.info(
                    f"Filtered out {len(projects_batch) - len(active_batch)} project(s) pending deletion"
                )

            if active_batch:
                yield active_batch

    async def get_groups(
        self,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch all groups accessible to the user.

        The ``GET /groups`` listing is cached so kinds that fan out from groups
        (issues, merge-requests, folders, …) reuse one pagination.

        Args:
            params: Optional parameters to pass to the GitLab API (e.g., min_access_level)
        """
        async for groups_batch in self._fetch_groups(params=params):
            yield groups_batch

    @cache_iterator_result()
    async def _fetch_groups(
        self,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Cached ``GET /groups`` pages."""
        request_params = {**self.DEFAULT_PARAMS}
        if params:
            request_params.update(params)

        async for groups_batch in self.rest.get_paginated_resource(
            "groups", params=request_params
        ):
            logger.info(f"Received batch with {len(groups_batch)} groups")
            # Exclude groups pending deletion (same grace-period behaviour as projects)
            active_batch = [
                g for g in groups_batch if not g.get("marked_for_deletion_on")
            ]
            if len(active_batch) < len(groups_batch):
                logger.info(
                    f"Filtered out {len(groups_batch) - len(active_batch)} group(s) pending deletion"
                )

            if active_batch:
                yield active_batch

    async def get_tags(
        self,
        projects_batch: list[dict[str, Any]],
        max_concurrent: int = 10,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch tags for each project in the batch.

        Args:
            projects_batch: List of projects to fetch tags for
            max_concurrent: Maximum number of concurrent requests
        """
        async for tags_batch in self.get_projects_resource_with_enrichment(
            projects_batch, "repository/tags", max_concurrent
        ):
            logger.info(f"Received batch with {len(tags_batch)} tags")
            yield tags_batch

    async def get_release(self, project_id: int, tag_name: str) -> dict[str, Any]:
        return await self.rest.send_api_request(
            "GET", f"projects/{project_id}/releases/{tag_name}"
        )

    async def get_releases(
        self,
        projects_batch: list[dict[str, Any]],
        max_concurrent: int = 10,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch releases for each project in the batch.

        Args:
            projects_batch: List of projects to fetch releases for
            max_concurrent: Maximum number of concurrent requests
        """
        async for releases_batch in self.get_projects_resource_with_enrichment(
            projects_batch, "releases", max_concurrent
        ):
            logger.info(f"Received batch with {len(releases_batch)} releases")
            yield releases_batch

    async def get_single_branch(
        self, project_id: str, project_path: str, branch_name: str
    ) -> dict[str, Any] | None:
        """Fetch a single branch by name from the given project."""
        encoded_id = quote(str(project_id), safe="")
        encoded_branch = quote(branch_name, safe="")
        branch = await self.rest.send_api_request(
            "GET", f"projects/{encoded_id}/repository/branches/{encoded_branch}"
        )
        if not branch:
            return None
        return self.enrich_with_project_path(branch, project_path)

    @staticmethod
    def _project_tree_ref(project: dict[str, Any]) -> str | None:
        """Return a usable default-branch ref for repository tree API calls.

        Empty or uninitialized GitLab projects may omit ``default_branch`` or
        return ``null``/``""``. Those projects have no tree to walk.
        """
        ref = project.get("default_branch")
        return ref if ref else None

    def _partition_projects_with_tree_ref(
        self, projects: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[str]]:
        searchable: list[dict[str, Any]] = []
        skipped: list[str] = []
        for project in projects:
            if self._project_tree_ref(project):
                searchable.append(project)
            else:
                skipped.append(
                    str(project.get("path_with_namespace", project.get("id")))
                )
        return searchable, skipped

    def _log_skipped_projects_without_default_branch(self, skipped: list[str]) -> None:
        if not skipped:
            return
        examples = skipped[:5]
        examples_msg = ", ".join(examples)
        more = len(skipped) - len(examples)
        if more > 0:
            examples_msg = f"{examples_msg}, ... (+{more} more)"
        logger.info(
            f"Skipping {len(skipped)} project(s) without a default branch "
            f"during repository tree search (examples: {examples_msg})"
        )

    async def _projects_to_search(
        self,
        repositories: list[str] | None,
        params: dict[str, Any] | None,
        *,
        require_tree_ref: bool,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Batches of projects to search: the listed repositories, or every accessible one.

        With ``require_tree_ref``, projects without a default branch (nothing to
        walk) are dropped and logged.
        """
        if repositories:
            logger.info(f"Searching across {len(repositories)} specific repositories")
            batches = self._get_listed_projects(repositories)
        else:
            logger.info("Searching across all accessible projects")
            batches = self.get_projects(params=params)

        async for batch in batches:
            if require_tree_ref:
                batch, skipped = self._partition_projects_with_tree_ref(batch)
                self._log_skipped_projects_without_default_branch(skipped)
            if batch:
                yield batch

    async def _get_listed_projects(
        self, repositories: list[str]
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """The projects behind the listed repository paths, as one batch; unreadable ones are skipped."""
        resolved = await asyncio.gather(
            *(self.get_project(repo) for repo in repositories)
        )
        projects = [project for project in resolved if project]
        if len(projects) < len(repositories):
            logger.warning(
                f"Skipping {len(repositories) - len(projects)} repositories that could not be read"
            )
        yield projects

    async def _fetch_default_branch(
        self, project: dict[str, Any], semaphore: asyncio.Semaphore
    ) -> dict[str, Any] | None:
        async with semaphore:
            default_branch = self._project_tree_ref(project)
            if not default_branch:
                return None
            return await self.get_single_branch(
                project["id"], project["path_with_namespace"], default_branch
            )

    async def _get_default_branches(
        self,
        projects_batch: list[dict[str, Any]],
        max_concurrent: int = 10,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        semaphore = asyncio.Semaphore(max_concurrent)
        results = await asyncio.gather(
            *[
                self._fetch_default_branch(project, semaphore)
                for project in projects_batch
            ],
            return_exceptions=True,
        )
        branches = []
        for project, result in zip(projects_batch, results):
            if isinstance(result, BaseException):
                logger.error(
                    f"Failed to fetch default branch for project "
                    f"'{project.get('path_with_namespace', project.get('id'))}': {result}"
                )
            elif isinstance(result, dict) and result:
                branches.append(result)
        if branches:
            logger.info(f"Received batch with {len(branches)} default branches")
            yield branches

    async def get_branches(
        self,
        projects_batch: list[dict[str, Any]],
        max_concurrent: int = 10,
        default_branches_only: bool = True,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        if default_branches_only:
            async for branches in self._get_default_branches(
                projects_batch, max_concurrent
            ):
                yield branches
        else:
            async for branches_batch in self.get_projects_resource_with_enrichment(
                projects_batch, "repository/branches", max_concurrent, params=params
            ):
                logger.info(f"Received batch with {len(branches_batch)} branches")
                yield branches_batch

    async def _enrich_project_resources(
        self,
        project: dict[str, Any],
        resource_iterator: AsyncIterator[list[dict[str, Any]]],
        full_project_enrichment: bool = False,
        skip_http_errors: frozenset[int] = frozenset(),
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Enrich resources with project information as they are fetched.

        When full_project_enrichment is False (default), injects only
        {"path_with_namespace": ...} via enrich_with_project_path.

        When full_project_enrichment is True, injects the full project object
        so the mapping layer can access any project field via .__project.<field>.
        """
        try:
            async for batch in resource_iterator:
                if batch:
                    yield [
                        (
                            {**resource, "__project": project}
                            if full_project_enrichment
                            else self.enrich_with_project_path(
                                resource, project["path_with_namespace"]
                            )
                        )
                        for resource in batch
                    ]
        except httpx.HTTPStatusError as e:
            if e.response.status_code in skip_http_errors:
                try:
                    error_detail = e.response.json().get("message")
                except Exception:
                    raise e
                logger.warning(
                    f"HTTP error {e.response.status_code} for project "
                    f"{project.get('path_with_namespace', project.get('id'))}: {error_detail}. "
                    f"Skipping enrichment of this resource."
                )
                return
            raise

    def enrich_with_project_path(
        self, resource: dict[str, Any], project_path: str
    ) -> dict[str, Any]:
        return {**resource, "__project": {"path_with_namespace": project_path}}

    async def get_projects_resource_with_enrichment(
        self,
        projects_batch: list[dict[str, Any]],
        resource_type: str,
        max_concurrent: int = 10,
        params: dict[str, Any] | None = None,
        full_project_enrichment: bool = False,
        skip_http_errors: frozenset[int] = frozenset(),
    ) -> AsyncIterator[list[dict[str, Any]]]:
        semaphore = asyncio.Semaphore(max_concurrent)
        tasks = [
            semaphore_async_iterator(
                semaphore,
                partial(
                    self._enrich_project_resources,
                    project,
                    self.rest.get_paginated_project_resource(
                        str(project["id"]), resource_type, params=params
                    ),
                    full_project_enrichment,
                    skip_http_errors,
                ),
            )
            for project in projects_batch
        ]
        async for batch in stream_async_iterators_tasks(*tasks):
            if batch:
                yield batch

    async def get_projects_resource(
        self,
        projects_batch: list[dict[str, Any]],
        resource_type: str,
        max_concurrent: int = 10,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        semaphore = asyncio.Semaphore(max_concurrent)
        tasks = [
            semaphore_async_iterator(
                semaphore,
                partial(
                    self.rest.get_paginated_project_resource,
                    str(project["id"]),
                    resource_type,
                    params=dict(params) if params else None,
                ),
            )
            for project in projects_batch
        ]

        async for batch in stream_async_iterators_tasks(*tasks):
            if batch:
                yield batch

    async def _get_pipeline_jobs(
        self, project_id: int | str, pipeline_params: dict[str, Any] | None = None
    ) -> AsyncIterator[list[dict[str, Any]]]:
        # First get pipelines
        async for pipeline_batch in self.rest.get_paginated_project_resource(
            str(project_id), "pipelines", params=pipeline_params
        ):
            # Then get jobs for each pipeline
            for pipeline in pipeline_batch:
                async for job_batch in self.rest.get_paginated_project_resource(
                    str(project_id),
                    f"pipelines/{pipeline['id']}/jobs",
                    params={"per_page": 100},
                ):
                    yield job_batch
                    break  # only yield first page of jobs per pipeline

    async def get_pipeline_jobs(
        self,
        project_batch: list[dict[str, Any]],
        max_concurrent: int = 10,
        pipeline_params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch jobs for each project in the batch, limited to first page (<=100 jobs per pipeline)."""

        semaphore = asyncio.Semaphore(max_concurrent)

        tasks = [
            semaphore_async_iterator(
                semaphore,
                partial(
                    self._get_pipeline_jobs,
                    project["id"],
                    dict(pipeline_params) if pipeline_params else None,
                ),
            )
            for project in project_batch
        ]

        async for batch in stream_async_iterators_tasks(*tasks):
            if batch:
                yield batch

    async def get_groups_resource(
        self,
        groups_batch: list[dict[str, Any]],
        resource_type: str,
        max_concurrent: int = 10,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        semaphore = asyncio.Semaphore(max_concurrent)
        tasks = [
            semaphore_async_iterator(
                semaphore,
                partial(
                    self.rest.get_paginated_group_resource,
                    str(group["id"]),
                    resource_type,
                    params,
                ),
            )
            for group in groups_batch
        ]

        async for batch in stream_async_iterators_tasks(*tasks):
            yield batch

    async def get_file_content(
        self, project_id: str, file_path: str, ref: str
    ) -> str | None:
        return await self.rest.get_file_content(project_id, file_path, ref)

    async def file_exists(self, project_id: str, scope: str, query: str) -> bool:
        params = {"scope": scope, "search": query}
        encoded_project_path = quote(project_id, safe="")
        path = f"projects/{encoded_project_path}/search"
        response = await self.rest.send_api_request("GET", path, params=params)
        return bool(response)

    async def get_parent_groups(
        self,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        all_group_ids = set()
        groups_by_id = {}

        async for group_batch in self.get_groups(params=params):
            for group in group_batch:
                group_id = group["id"]
                all_group_ids.add(group_id)
                groups_by_id[group_id] = group

        top_level_groups = [
            group
            for group in groups_by_id.values()
            if group.get("parent_id") is None
            or group.get("parent_id") not in all_group_ids
        ]

        if top_level_groups:
            yield top_level_groups

    async def search_files(
        self,
        scope: str,
        query: SearchQuery,
        skip_parsing: bool = False,
        repositories: list[str] | None = None,
        params: dict[str, Any] | None = None,
        max_concurrent: int = 10,
        strategy: str = "repositoryTree",
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Search for files based on the specified strategy.

        Args:
            query: The parsed search path, built once by the caller and threaded
                through every strategy so the query string is never rebuilt.
            strategy: One of "projectSearch", "repositoryTree", or "groupSearch".
                - repositoryTree: Search across all accessible projects using tree API
                - projectSearch: Search across all accessible projects via Search API
                - groupSearch: Search across groups (with fallback to projectSearch if no results)

            GitLab's Search API (groupSearch / projectSearch) does not guarantee complete
            results; see https://docs.gitlab.com/user/search/advanced_search/#known-issues
        """
        should_use_tree = strategy == "repositoryTree"

        if strategy in ("projectSearch", "repositoryTree"):
            logger.info(
                f"Using {'repository tree' if should_use_tree else 'project-level'} file search "
                f"for path pattern '{query.path}'."
            )
            async for batch in self.search_files_in_projects(
                scope,
                query,
                skip_parsing=skip_parsing,
                repositories=repositories,
                params=params,
                should_use_tree=should_use_tree,
                max_concurrent=max_concurrent,
            ):
                yield batch
        else:
            logger.info(
                f"Using group-level file search for path pattern '{query.path}'."
            )
            has_group_results = False
            async for batch in self._search_files_by_groups(
                scope, query, repositories, skip_parsing, params, max_concurrent
            ):
                has_group_results = True
                yield batch

            if not has_group_results and not repositories:
                logger.info(
                    "Group-level file search returned no results. "
                    "Falling back to project-level file search."
                )
                async for batch in self.search_files_in_projects(
                    scope,
                    query,
                    skip_parsing=skip_parsing,
                    params=params,
                    should_use_tree=False,
                    max_concurrent=max_concurrent,
                ):
                    yield batch

    async def _search_files_by_groups(
        self,
        scope: str,
        query: SearchQuery,
        repositories: list[str] | None = None,
        skip_parsing: bool = False,
        params: dict[str, Any] | None = None,
        max_concurrent: int = 10,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Search files by groups or repositories (internal helper)."""
        logger.info(f"Starting file search with path pattern: '{query.path}'")

        semaphore = asyncio.BoundedSemaphore(max_concurrent)
        if repositories:
            logger.info(
                f"Searching for {query.path} across {len(repositories)} specific repositories"
            )
            async for projects in self._get_listed_projects(repositories):
                tasks = [
                    semaphore_async_iterator(
                        semaphore,
                        partial(
                            self._search_files_in_repository,
                            project,
                            scope,
                            query,
                            skip_parsing,
                        ),
                    )
                    for project in projects
                ]
                async for batch in stream_async_iterators_tasks(*tasks):
                    yield batch
        else:
            logger.info(f"Searching for {query.path} across groups")
            async for top_level_groups in self.get_parent_groups(
                params=params,
            ):
                logger.info(
                    f"Found {len(top_level_groups)} top-level searchable groups"
                )

                tasks = [
                    semaphore_async_iterator(
                        semaphore,
                        partial(
                            self._search_files_in_group,
                            str(group["id"]),
                            scope,
                            query,
                            skip_parsing,
                        ),
                    )
                    for group in top_level_groups
                ]
                async for batch in stream_async_iterators_tasks(*tasks):
                    yield batch

    async def search_files_in_projects(
        self,
        scope: str,
        query: SearchQuery,
        skip_parsing: bool = False,
        repositories: list[str] | None = None,
        params: dict[str, Any] | None = None,
        should_use_tree: bool = False,
        max_concurrent: int = 10,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Search for files across accessible projects or specific repositories.

        Args:
            repositories: List of specific repository paths to search. If None or empty,
                         searches across all accessible projects.
            params: Project filter parameters (only used when repositories is None).
            should_use_tree: Whether to use the repository tree API for searching.
        """
        logger.info(
            f"Starting project-level file search with path pattern: '{query.path}' using params: {params}"
        )
        semaphore = asyncio.BoundedSemaphore(max_concurrent)

        async for projects in self._projects_to_search(
            repositories, params, require_tree_ref=should_use_tree
        ):
            tasks = [
                semaphore_async_iterator(
                    semaphore,
                    partial(
                        self._search_files_in_repository,
                        project,
                        scope,
                        query,
                        skip_parsing,
                        should_use_tree=should_use_tree,
                    ),
                )
                for project in projects
            ]
            async for batch in stream_async_iterators_tasks(*tasks):
                yield batch

    async def get_repository_tree(
        self,
        project: dict[str, Any],
        path: str,
        ref: str = "main",
        *,
        recursive: bool | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch repository tree items for a project.

        ``path`` may be a concrete directory or a glob. When ``recursive`` is
        omitted, wildcards recurse under the literal prefix before the first
        glob segment; concrete paths list that directory non-recursively.
        Pass ``recursive`` explicitly when ``path`` is already a tree API path
        (including ``""`` for the repository root).
        """
        project_path = project["path_with_namespace"]
        if recursive is None:
            api_path, recursive = _repository_tree_params(path)
        else:
            api_path = path

        params = {
            "ref": ref,
            "path": api_path,
            "recursive": recursive,
        }
        async for batch in self.rest.get_paginated_project_resource(
            project_path, "repository/tree", params
        ):
            if batch:
                yield batch

    async def get_repository_folders(
        self, path: str, repository: str, branch: str | None = None
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Search for folders in specified repositories only."""
        project_and_branch = await self._project_and_branch(repository, branch)
        if project_and_branch is None:
            return
        project, effective_branch = project_and_branch
        async for folders_batch in self._list_folders(project, path, effective_branch):
            yield folders_batch

    async def _project_and_branch(
        self, repository: str, branch: str | None
    ) -> tuple[dict[str, Any], str] | None:
        """The project and the branch to read, or ``None`` for an unreadable or empty project."""
        project = await self.get_project(repository)
        if not project:
            return None
        effective_branch = branch or self._project_tree_ref(project)
        return (project, effective_branch) if effective_branch else None

    async def _list_folders(
        self, project: dict[str, Any], path: str, branch: str
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Every folder matching ``path`` in the project's tree."""
        is_wildcard = is_wildcard_path(path)
        async for items_batch in self.get_repository_tree(project, path, branch):
            folders_batch = [
                {"folder": item, "repo": project, "__branch": branch}
                for item in items_batch
                if item.get("type") == "tree"
                and (
                    not is_wildcard
                    or glob.globmatch(item.get("path", ""), path, flags=PATH_GLOB_FLAGS)
                )
            ]
            if folders_batch:
                yield folders_batch

    async def enrich_merge_requests(
        self,
        batch: list[dict[str, Any]],
        *,
        selector: "GitlabMergeRequestSelector",
        max_concurrent: int = 10,
        resync: bool = False,
    ) -> list[dict[str, Any]]:
        """Attach opt-in commits, notes, and head CI onto a batch."""
        if not batch or not selector.needs_enrichment:
            return batch

        logger.info(
            f"Enriching {len(batch)} merge requests "
            f"(commits={selector.enrich_with_commits}, "
            f"discussion={selector.enrich_with_review_discussion}, "
            f"headChecks={selector.enrich_with_head_checks}, "
            f"resync={resync})"
        )
        return await self._enrich_batch(
            batch,
            partial(
                self._attach_merge_request_enrichment,
                selector=selector,
                resync=resync,
            ),
            max_concurrent,
        )

    async def _attach_merge_request_enrichment(
        self,
        merge_request: dict[str, Any],
        *,
        selector: "GitlabMergeRequestSelector",
        resync: bool,
    ) -> dict[str, Any]:
        project_id: int | None = merge_request.get("project_id")
        iid: int | None = merge_request.get("iid")
        if project_id is None or iid is None:
            logger.warning(
                "Skipping merge request enrichment; missing project_id or iid "
                f"(id={merge_request.get('id')!r})"
            )
            attach_checks_summary(merge_request)
            return merge_request

        pipeline_jobs: list[GitlabPipelineJob] | None = None
        try:
            fetchers: list[tuple[str, Awaitable[Any]]] = []
            if selector.enrich_with_head_checks:
                fetchers.append(
                    (
                        "head_checks",
                        self._get_head_checks_jobs(
                            merge_request,
                            project_id,
                            iid,
                            selector=selector,
                            resync=resync,
                        ),
                    )
                )
            if selector.enrich_with_commits:
                fetchers.append(
                    ("commits", self.get_merge_request_commits(project_id, iid))
                )
            if selector.enrich_with_review_discussion:
                fetchers.append(
                    ("notes", self.get_merge_request_notes(project_id, iid))
                )
                fetchers.append(
                    ("approvals", self.get_merge_request_approvals(project_id, iid))
                )

            results = await asyncio.gather(
                *(coro for _, coro in fetchers),
                return_exceptions=True,
            )

            agent_logins = frozenset(selector.coding_agent_usernames)
            notes_result: MergeRequestEnrichmentFetchResult | None = None
            approvals_result: GitlabMergeRequestApprovals | None = None
            for (label, _), result in zip(fetchers, results):
                if label == "head_checks":
                    if isinstance(result, BaseException):
                        logger.warning(
                            f"Head checks enrichment failed for merge request "
                            f"{project_id}!{iid}: {result}"
                        )
                    else:
                        pipeline_jobs = cast(list[GitlabPipelineJob] | None, result)
                elif label == "commits":
                    _apply_merge_request_commits_enrichment(
                        merge_request,
                        cast(MergeRequestEnrichmentFetchResult, result),
                        project_id=project_id,
                        iid=iid,
                        coding_agent_logins=agent_logins,
                    )
                elif label == "notes":
                    notes_result = result
                    _apply_merge_request_notes_enrichment(
                        merge_request,
                        cast(MergeRequestEnrichmentFetchResult, result),
                        project_id=project_id,
                        iid=iid,
                        coding_agent_logins=agent_logins,
                    )
                else:
                    if isinstance(result, BaseException):
                        logger.warning(
                            f"approvals enrichment failed for merge request "
                            f"{project_id}!{iid}: {result}"
                        )
                    else:
                        approvals_result = result

            if selector.enrich_with_review_discussion:
                await self._attach_merge_request_review_summary(
                    merge_request,
                    notes_result,
                    approvals_result,
                    project_id=project_id,
                    iid=iid,
                )
        except Exception as e:
            logger.warning(
                f"Merge request enrichment failed for merge request "
                f"{project_id}!{iid}: {e}"
            )

        attach_checks_summary(merge_request, pipeline_jobs)
        return merge_request

    async def _attach_merge_request_review_summary(
        self,
        merge_request: dict[str, Any],
        notes: MergeRequestEnrichmentFetchResult | None,
        approvals: GitlabMergeRequestApprovals | None,
        *,
        project_id: int,
        iid: int,
    ) -> None:
        """Attach ``__reviewSummary`` (review status relative to the head commit).

        The diff versions, which date the head push, are fetched only when a request
        for changes is still pending, since only then does the push time matter.
        """
        if not isinstance(notes, list):
            summary = MergeRequestReviewSummary(review_status=ReviewStatus.UNKNOWN)
        else:
            change_requests = MergeRequestChangeRequests.from_notes(notes)
            pushed_at = None
            if change_requests.pending_requested_at:
                try:
                    versions = await self.get_merge_request_diff_versions(
                        project_id, iid
                    )
                    pushed_at = head_pushed_at(versions, merge_request.get("sha"))
                except Exception as e:
                    logger.warning(
                        f"diff versions enrichment failed for merge request "
                        f"{project_id}!{iid}: {e}"
                    )
            summary = MergeRequestReviewSummary.build(
                change_requests, approvals, pushed_at
            )
        merge_request["__reviewSummary"] = summary.dict()

    async def _enrich_batch(
        self,
        batch: list[dict[str, Any]],
        enrich_func: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
        max_concurrent: int = 10,
    ) -> list[dict[str, Any]]:
        semaphore = asyncio.Semaphore(max_concurrent)
        tasks = [self._enrich_item(item, enrich_func, semaphore) for item in batch]
        return await asyncio.gather(*tasks)

    async def _enrich_item(
        self,
        item: dict[str, Any],
        enrich_func: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
        semaphore: asyncio.Semaphore,
    ) -> dict[str, Any]:
        async with semaphore:
            return await enrich_func(item)

    async def _enrich_file_with_repo(
        self,
        file: dict[str, Any],
    ) -> dict[str, Any]:
        repo = await self.get_project(file["project_id"])
        return {"file": file, "repo": repo}

    async def _enrich_files_with_repos(
        self,
        files_batch: list[dict[str, Any]],
        max_concurrent: int = 10,
    ) -> list[dict[str, Any]]:
        enriched_batch = await self._enrich_batch(
            files_batch, self._enrich_file_with_repo, max_concurrent
        )
        return [item for item in enriched_batch if item["repo"] is not None]

    async def _enrich_project_with_languages(
        self, project: dict[str, Any]
    ) -> dict[str, Any]:
        project_path = project.get("path_with_namespace", str(project["id"]))
        logger.debug(f"Enriching {project_path} with languages")
        languages = await self.rest.get_project_languages(project_path)
        logger.info(f"Fetched languages for {project_path}: {languages}")
        project["__languages"] = languages
        return project

    async def _enrich_project_with_search_queries(
        self, project: dict[str, Any], search_queries: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Enrich a project with search query results.

        Each search query is executed against the project using the GitLab search API.
        Results are stored under project["__searchQueries"][<name>] as a boolean.

        Args:
            project: The project data dictionary
            search_queries: List of dicts with 'name', 'scope', and 'query' keys
        """
        project_id = project.get("path_with_namespace") or str(project["id"])
        project_path = project.get("path_with_namespace", str(project["id"]))
        logger.debug(
            f"Enriching {project_path} with {len(search_queries)} search queries"
        )

        search_results: dict[str, Any] = {}
        for sq in search_queries:
            name = sq["name"]
            scope = sq.get("scope", "blobs")
            query = sq["query"]
            try:
                result = await self.file_exists(project_id, scope, query)
                search_results[name] = result
            except Exception as e:
                logger.warning(
                    f"Failed to execute search query '{name}' (scope={scope}, query={query}) "
                    f"for project {project_path}: {e}"
                )
                search_results[name] = None

        project["__searchQueries"] = search_results
        return project

    async def get_group_members(
        self, group_id: str, include_bot_members: bool, include_inherited_members: bool
    ) -> AsyncIterator[list[dict[str, Any]]]:
        members_api = "members/all" if include_inherited_members else "members"
        logger.info(f"Fetching members for group {group_id} with {members_api} API")
        async for batch in self.rest.get_paginated_group_resource(
            group_id, members_api
        ):
            filtered_batch = [
                member
                for member in batch
                if include_bot_members or not is_bot_member(member)
            ]
            if not filtered_batch:
                continue
            logger.info(
                f"Fetched {len(filtered_batch)} member(s) from '{members_api}' for group '{group_id}'"
            )
            yield filtered_batch

    async def enrich_group_with_members(
        self,
        group: dict[str, Any],
        include_bot_members: bool,
        include_inherited_members: bool,
    ) -> dict[str, Any]:
        logger.info(f"Enriching group {group['id']} with members")
        members = []
        async for members_batch in self.get_group_members(
            group["id"], include_bot_members, include_inherited_members
        ):
            for member in members_batch:
                row = _member_row_for_port(member, f"group {group['id']}")
                if row:
                    members.append(row)

        group["__members"] = members
        return group

    async def get_project_members(
        self,
        project_id: str,
        include_bot_members: bool,
        include_inherited_members: bool,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        members_api = "members/all" if include_inherited_members else "members"
        logger.info(f"Fetching members for project {project_id} with {members_api} API")
        async for batch in self.rest.get_paginated_project_resource(
            str(project_id), members_api
        ):
            if not batch:
                continue
            filtered_batch = [
                member
                for member in batch
                if not is_bot_member(member) or include_bot_members
            ]
            if filtered_batch:
                logger.info(
                    f"Fetched {len(filtered_batch)} member(s) from '{members_api}' for project '{project_id}'"
                )
                yield filtered_batch

    async def enrich_project_with_members(
        self,
        project: dict[str, Any],
        include_bot_members: bool,
        include_inherited_members: bool,
    ) -> dict[str, Any]:
        logger.info(f"Enriching project {project['id']} with members")
        members = []
        async for members_batch in self.get_project_members(
            str(project["id"]), include_bot_members, include_inherited_members
        ):
            for member in members_batch:
                row = _member_row_for_port(member, f"project {project['id']}")
                if row:
                    members.append(row)

        project["__members"] = members
        return project

    async def _get_file_content_with_ref_heal(
        self, project_id: str, file_path: str, ref: str
    ) -> tuple[dict[str, Any], str]:
        """Fetch file content, retrying with default_branch when the ref fails.

        Stale refs from GitLab blob search are mainly a group-search issue; project
        search omits ref so GitLab searches the default branch, and repository tree
        uses it explicitly. Webhooks use live commit SHAs from push events, not
        search-index refs.
        """
        file_data = await self.rest.get_file_data(project_id, file_path, ref)

        if not file_data:
            project = await self.get_project(project_id)
            if project:
                default_branch = project.get("default_branch")
                if default_branch and default_branch != ref:
                    logger.info(
                        f"Retrying file fetch for '{file_path}' in project "
                        f"'{project_id}' with default_branch '{default_branch}' "
                        f"(original ref '{ref}' returned empty)"
                    )
                    ref = default_branch
                    file_data = await self.rest.get_file_data(
                        project_id, file_path, ref
                    )

        return file_data or {}, ref

    async def _process_file(
        self, file: dict[str, Any], context: str, skip_parsing: bool = False
    ) -> dict[str, Any]:
        file_path = file.get("path", "")
        project_id = str(file["project_id"])
        ref = file.get("ref") or "main"

        file_data, ref = await self._get_file_content_with_ref_heal(
            project_id, file_path, ref
        )
        file_data["project_id"] = project_id
        file_data["path"] = file_path

        if (
            not skip_parsing
            and "content" in file_data
            and file_path.endswith(PARSEABLE_EXTENSIONS)
        ):
            parsed_content = await anyio.to_thread.run_sync(
                parse_file_content, file_data["content"], file_path, context
            )
            parsed_content = await self._resolve_file_references(
                parsed_content, project_id, ref
            )
            file_data["content"] = parsed_content

        return file_data

    async def _process_file_batch(
        self,
        batch: list[dict[str, Any]],
        context: str,
        skip_parsing: bool = False,
    ) -> list[dict[str, Any]]:
        """Process a batch of files concurrently and return the full result."""
        tasks = [self._process_file(file, context, skip_parsing) for file in batch]
        return await asyncio.gather(*tasks)

    async def _search_files_in_repository(
        self,
        project: dict[str, Any],
        scope: str,
        query: SearchQuery,
        skip_parsing: bool = False,
        should_use_tree: bool = False,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Search for files in one repository."""
        repo_path = project["path_with_namespace"]
        logger.debug(
            f"Starting search in repository '{repo_path}' for query '{query.path}' with scope '{scope}'"
        )

        search_handler = (
            self._match_files_with_repository_tree(project, query)
            if should_use_tree
            else self._match_files_with_project_search(repo_path, scope, query)
        )

        async for file_batch in search_handler:
            logger.debug(f"Found {len(file_batch)} files in '{repo_path}'")
            processed_batch = await self._process_file_batch(
                file_batch, repo_path, skip_parsing
            )
            if processed_batch:
                yield processed_batch

    async def _match_files_with_project_search(
        self, repo: str, scope: str, query: SearchQuery
    ) -> AsyncIterator[list[dict[str, Any]]]:
        params = {"scope": scope, "search": query.to_query_string()}
        encoded_repo = quote(repo, safe="")
        search_path = f"projects/{encoded_repo}/search"
        try:
            async for file_batch in self.rest.get_paginated_resource(
                search_path, params=params
            ):
                yield file_batch
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (400, 404):
                raise
            logger.warning(
                f"Project blob search failed for repository '{repo}' "
                f"(status {e.response.status_code}): {e.response.text}. "
                "Skipping repository and continuing with remaining repositories."
            )

    async def _match_files_with_repository_tree(
        self, project: dict[str, Any], query: SearchQuery
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Search for files in specified repository matching the given path pattern.

        A pathless pattern (no directory component, e.g. ``*.yaml`` or ``readme.md``)
        matches by filename anywhere in the repository, mirroring the search API's
        ``filename:`` behavior: it is expanded to ``**/<filename>`` so the whole tree
        is walked recursively and matches in subdirectories are not missed. A pattern
        with a directory component is matched against the full path as given.
        """
        async for batch in self._match_files_with_repository_tree_patterns(
            project, [query.path]
        ):
            yield batch

    async def _match_files_with_repository_tree_patterns(
        self,
        project: dict[str, Any],
        path_patterns: list[str],
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Match multiple path globs with the minimum set of repository tree walks.

        Patterns that share a fixed prefix (or whose roots nest) share a single
        recursive tree listing; results are filtered against every pattern in memory.
        """
        if not path_patterns:
            return

        ref = self._project_tree_ref(project)
        if not ref:
            return

        match_patterns: list[str] = []
        # (api_path, recursive) — exact file paths keep a non-recursive directory list.
        walks: set[tuple[str, bool]] = set()
        for path_pattern in path_patterns:
            query = build_search_query(path_pattern)
            match_pattern = tree_match_pattern(query)
            match_patterns.append(match_pattern)
            if is_wildcard_path(match_pattern):
                walks.add((_literal_tree_prefix(match_pattern), True))
            else:
                walks.add((query.directory or "", False))

        if any(path == "" and recursive for path, recursive in walks):
            walk_list: list[tuple[str, bool]] = [("", True)]
        else:
            recursive_roots = _minimize_tree_roots(
                {path for path, recursive in walks if recursive}
            )
            covered = set(recursive_roots)
            walk_list = [(root, True) for root in recursive_roots]
            for path, recursive in sorted(walks):
                if recursive:
                    continue
                if any(
                    path == parent or path.startswith(f"{parent}/")
                    for parent in covered
                ):
                    continue
                walk_list.append((path, False))
                covered.add(path)

        seen_paths: set[str] = set()
        for api_path, recursive in walk_list:
            async for items_batch in self.get_repository_tree(
                project, api_path, ref, recursive=recursive
            ):
                files_batch = [
                    {
                        **item,
                        "ref": ref,
                        "project_id": project["id"],
                    }
                    for item in items_batch
                    if item["type"] == "blob"
                    and item["path"] not in seen_paths
                    and any(
                        glob.globmatch(
                            item["path"],
                            match_pattern,
                            flags=PATH_GLOB_FLAGS,
                        )
                        for match_pattern in match_patterns
                    )
                ]
                for file_item in files_batch:
                    seen_paths.add(file_item["path"])
                if files_batch:
                    yield files_batch

    async def _resolve_repositories(
        self, repositories: Sequence[str | dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Project dicts for a mix of project dicts and path/id strings; unreadable ones are skipped."""
        resolved = await asyncio.gather(
            *(
                self.get_project(repo) if isinstance(repo, str) else _as_project(repo)
                for repo in repositories
            )
        )
        return [project for project in resolved if project]

    async def search_files_matching_patterns(
        self,
        path_patterns: list[str],
        *,
        skip_parsing: bool = False,
        repositories: Sequence[str | dict[str, Any]] | None = None,
        params: dict[str, Any] | None = None,
        max_concurrent: int = 10,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Discover files matching any path pattern via scoped repository tree walks.

        ``repositories`` are project dicts the caller already fetched; without
        them, every accessible project is searched.
        """
        if not path_patterns:
            return

        logger.info(
            f"Using repository tree search for {len(path_patterns)} path pattern(s)"
        )
        semaphore = asyncio.BoundedSemaphore(max_concurrent)

        async def _search_repo(
            project: dict[str, Any],
        ) -> AsyncIterator[list[dict[str, Any]]]:
            async for file_batch in self._match_files_with_repository_tree_patterns(
                project, path_patterns
            ):
                processed_batch = await self._process_file_batch(
                    file_batch, project["path_with_namespace"], skip_parsing
                )
                if processed_batch:
                    yield processed_batch

        if repositories:
            projects = await self._resolve_repositories(repositories)
            searchable, skipped = self._partition_projects_with_tree_ref(projects)
            self._log_skipped_projects_without_default_branch(skipped)
            if not searchable:
                return
            tasks = [
                semaphore_async_iterator(semaphore, partial(_search_repo, project))
                for project in searchable
            ]
            async for batch in stream_async_iterators_tasks(*tasks):
                yield batch
            return

        async for projects_batch in self.get_projects(params=params):
            searchable, skipped = self._partition_projects_with_tree_ref(projects_batch)
            self._log_skipped_projects_without_default_branch(skipped)
            if not searchable:
                continue
            tasks = [
                semaphore_async_iterator(
                    semaphore,
                    partial(_search_repo, project),
                )
                for project in searchable
            ]
            async for batch in stream_async_iterators_tasks(*tasks):
                yield batch

    async def _search_files_in_group_projects(
        self,
        group_id: str,
        scope: str,
        query: SearchQuery,
        skip_parsing: bool = False,
        max_concurrent: int = 10,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        semaphore = asyncio.BoundedSemaphore(max_concurrent)
        async for projects_batch in self.rest.get_paginated_group_resource(
            group_id, "projects"
        ):
            tasks = [
                semaphore_async_iterator(
                    semaphore,
                    partial(
                        self._search_files_in_repository,
                        project,
                        scope,
                        query,
                        skip_parsing,
                    ),
                )
                for project in projects_batch
            ]
            async for batch in stream_async_iterators_tasks(*tasks):
                yield batch

    async def _search_files_in_group(
        self,
        group_id: str,
        scope: str,
        query: SearchQuery,
        skip_parsing: bool = False,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        logger.info(
            f"Starting search in group '{group_id}' for query '{query.path}' with scope '{scope}'"
        )

        # Advanced Search is unavailable for some groups (common on GitLab.com
        # free tiers). Cache capability misses so later queries skip advanced search.
        if scope == "blobs" and group_id in self._groups_without_advanced_search:
            async for batch in self._search_files_in_group_projects(
                group_id, scope, query, skip_parsing
            ):
                yield batch
            return

        params = {
            "scope": scope,
            "search": query.to_query_string(),
            "search_type": "advanced",
        }
        path = f"groups/{quote(group_id, safe='')}/search"

        try:
            async for file_batch in self.rest.get_paginated_resource(
                path, params=params
            ):
                logger.info(f"Found {len(file_batch)} files in group {group_id} search")
                processed_batch = await self._process_file_batch(
                    file_batch, group_id, skip_parsing
                )
                if processed_batch:
                    yield processed_batch
        except httpx.HTTPStatusError as e:
            if not (scope == "blobs" and self._is_advanced_search_unavailable(e)):
                raise
            self._groups_without_advanced_search.add(group_id)
            logger.warning(
                f"Group advanced search unavailable for group {group_id} "
                f"(query={query!r}); falling back to project-level search "
                "for remaining queries"
            )
            async for batch in self._search_files_in_group_projects(
                group_id, scope, query, skip_parsing
            ):
                yield batch

    @staticmethod
    def _is_advanced_search_unavailable(error: httpx.HTTPStatusError) -> bool:
        """True only for capability 400s, not request-specific validation errors."""
        if error.response.status_code != 400:
            return False
        try:
            raw = error.response.json().get("message", "")
        except Exception:
            return False
        if isinstance(raw, list):
            message = " ".join(str(part) for part in raw)
        else:
            message = str(raw)
        error_messages = (
            "Scope 'blobs' is not available for this search",
            "Advanced search is not available",
        )
        if any(error_message in message for error_message in error_messages):
            return True
        # Broader match for GitLab version / plan messaging variants.
        lowered = message.lower()
        return (
            "advanced search" in lowered or "scope 'blobs' is not available" in lowered
        )

    async def _resolve_file_references(
        self, data: dict[str, Any] | list[Any] | Any, project_id: str, ref: str
    ) -> dict[str, Any] | list[Any] | Any:
        """Find and replace file:// references with their content."""
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, str) and value.startswith("file://"):
                    if value.startswith("file:///"):
                        continue
                    file_path = value[7:].lstrip("/")
                    try:
                        content = await self.get_file_content(
                            project_id, file_path, ref
                        )
                    except httpx.HTTPError as e:
                        logger.warning(
                            f"Failed to resolve file:// reference '{value}' in project "
                            f"'{project_id}' (ref '{ref}'): {e}. Leaving reference unresolved."
                        )
                        continue
                    data[key] = content
                elif isinstance(value, dict | list):
                    data[key] = await self._resolve_file_references(
                        value, project_id, ref
                    )

        elif isinstance(data, list):
            for index, item in enumerate(data):
                data[index] = await self._resolve_file_references(item, project_id, ref)

        return data

    async def get_deployments(
        self,
        projects_batch: list[dict[str, Any]],
        max_concurrent: int = 10,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Fetch deployments for each project in the batch, enriched with project data."""
        async for batch in self.get_projects_resource_with_enrichment(
            projects_batch,
            "deployments",
            max_concurrent,
            params=params,
            full_project_enrichment=True,
            skip_http_errors=frozenset({400}),
        ):
            logger.info(f"Received batch with {len(batch)} deployments")
            yield batch

    async def get_single_deployment(
        self, project_id: int | str, deployment_id: int
    ) -> dict[str, Any] | None:
        """Fetch a single deployment by ID from the given project."""
        encoded_project_id = quote(str(project_id), safe="")
        path = f"projects/{encoded_project_id}/deployments/{deployment_id}"
        deployment = await self.rest.send_api_request("GET", path)
        if not deployment:
            return None
        return deployment

    async def trigger_pipeline(
        self,
        project_id: str | int,
        ref: str,
        variables: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Trigger a CI/CD pipeline on the given project and ref."""
        encoded_id = quote(str(project_id), safe="")
        data: dict[str, Any] = {"ref": ref}
        if variables:
            data["variables"] = variables
        return await self.rest.send_api_request(
            "POST", f"projects/{encoded_id}/pipeline", data=data
        )

    async def create_merge_request(
        self,
        project_id: str | int,
        source_branch: str,
        target_branch: str,
        title: str,
    ) -> dict[str, Any]:
        """Create a merge request in the given project."""
        encoded_id = quote(str(project_id), safe="")
        data = {
            "source_branch": source_branch,
            "target_branch": target_branch,
            "title": title,
        }
        return await self.rest.send_api_request(
            "POST", f"projects/{encoded_id}/merge_requests", data=data
        )

    async def update_merge_request(
        self,
        project_id: str | int,
        merge_request_iid: str | int,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Update a merge request on the given project."""
        encoded_id = quote(str(project_id), safe="")
        return await self.rest.send_api_request(
            "PUT",
            f"projects/{encoded_id}/merge_requests/{merge_request_iid}",
            data=data,
        )

    async def merge_merge_request(
        self,
        project_id: str | int,
        merge_request_iid: int,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        encoded_id = quote(str(project_id), safe="")
        return await self.rest.send_api_request(
            "PUT",
            f"projects/{encoded_id}/merge_requests/{merge_request_iid}/merge",
            data=data,
            retry=False,
        )

    async def create_merge_request_note(
        self,
        project_id: str,
        merge_request_iid: int,
        body: str,
    ) -> dict[str, Any]:
        encoded_id = quote(project_id, safe="")
        path = f"projects/{encoded_id}/merge_requests/{merge_request_iid}/notes"
        return await self.rest.send_api_request("POST", path, data={"body": body})

    async def award_merge_request_note_emoji(
        self,
        project_id: str,
        merge_request_iid: int,
        note_id: int,
        name: str,
    ) -> dict[str, Any]:
        encoded_id = quote(project_id, safe="")
        path = (
            f"projects/{encoded_id}/merge_requests/{merge_request_iid}/notes/"
            f"{note_id}/award_emoji"
        )
        return await self.rest.send_api_request("POST", path, data={"name": name})

    async def list_merge_request_note_award_emojis(
        self,
        project_id: str,
        merge_request_iid: int,
        note_id: int,
    ) -> list[AwardEmoji] | None:
        """Return every award on the note, or None if GitLab answered 403/404."""
        encoded_id = quote(project_id, safe="")
        path = (
            f"projects/{encoded_id}/merge_requests/{merge_request_iid}/notes/"
            f"{note_id}/award_emoji"
        )
        page_size = RestClient.DEFAULT_PAGE_SIZE
        awards: list[AwardEmoji] = []
        page = 1
        while True:
            response = await self.rest.send_api_request(
                "GET", path, params={"per_page": page_size, "page": page}
            )
            # send_api_request turns a GET 403/404 into {}, so a non-list means
            # the note could not be read, not that it has no reactions.
            if not isinstance(response, list):
                return None
            awards.extend(AwardEmoji.parse_obj(award) for award in response)
            if len(response) < page_size:
                return awards
            page += 1

    async def revoke_merge_request_note_award_emoji(
        self,
        project_id: str,
        merge_request_iid: int,
        note_id: int,
        award_id: int,
    ) -> dict[str, Any]:
        encoded_id = quote(project_id, safe="")
        path = (
            f"projects/{encoded_id}/merge_requests/{merge_request_iid}/notes/"
            f"{note_id}/award_emoji/{award_id}"
        )
        return await self.rest.send_api_request("DELETE", path)

    def get_rate_limit_status(self) -> RateLimitInfo | None:
        """Return the most-recently observed rate-limit info, or None if unknown."""
        return self.rest._rate_limiter.rate_limit_info
