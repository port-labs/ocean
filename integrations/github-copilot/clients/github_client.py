from typing import Any
from collections.abc import AsyncGenerator
from datetime import datetime
from port_ocean.utils.async_iterators import stream_async_iterators_tasks

import httpx
import json
import re
from loguru import logger
from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY
from port_ocean.utils.cache import cache_iterator_result
from urllib.parse import parse_qs, urlparse
from itertools import batched

from .exceptions import (
    AgentTasksAccessError,
    OrganizationNotFoundError,
    ResourceUnavailableError,
)
from .github_endpoints import GithubEndpoints
from .retry_transport import create_github_http_client, is_rate_limit_response


class GitHubClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        enterprise_name: str | None = None,
        organization: str | None = None,
    ):
        self._token = token
        self._client = create_github_http_client()
        self._headers = self._get_headers()
        self.base_url = base_url
        self.enterprise_name = enterprise_name
        self.organization = organization
        self._user_cache: dict[int, dict[str, Any]] = {}
        self.NEXT_PATTERN = re.compile(r'<([^>]+)>; rel="next"')
        self.pagination_page_size_limit = 100
        self.pagination_header_name = "Link"
        self.copilot_disabled_status_code = 422
        self.forbidden_status_code = 403

    def _get_required_enterprise_slug(self) -> str:
        if not self.enterprise_name:
            raise ValueError("Enterprise slug must be set to use this method")
        return self.enterprise_name

    def _get_required_organization(self) -> str:
        if not self.organization:
            raise ValueError(
                "githubOrganization must be set to use Copilot agent tasks and sessions"
            )
        return self.organization

    async def get_organizations(self) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yields every organization the token can see. Used by the metrics kinds."""
        async for organizations in self._get_paginated_data(
            GithubEndpoints.LIST_ACCESSIBLE_ORGS.value
        ):
            yield organizations

    async def get_organization(self) -> dict[str, Any]:
        """
        Returns the configured organization. Used by the agent kinds: they need a
        fine-grained PAT, which gets an empty list from /user/orgs.
        """
        organization = self._get_required_organization()
        url = self._resolve_route_params(
            GithubEndpoints.GET_ORGANIZATION.value, {"org": organization}
        )
        response = await self._send_api_request("get", url)
        if not response:
            # Fail the resync: an empty one would delete what was synced.
            raise OrganizationNotFoundError(
                f"Configured githubOrganization '{organization}' was not found, "
                "or the token can't access it"
            )
        return response.json()

    async def get_organization_usage_metrics(
        self, organization: dict[str, Any]
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        "Fetches the 28-day usage manifest and downloads metrics from signed URLs."
        logger.info(
            f"Fetching organization metrics download links for {organization['login']}"
        )
        url = self._resolve_route_params(
            GithubEndpoints.COPILOT_ORGANIZATION_METRICS_28_DAY.value,
            {"org": organization["login"]},
        )
        response = await self._send_api_request(
            "get",
            url,
            ignore_status_code=[self.forbidden_status_code],
        )

        if not response:
            logger.info(
                f"No usage metrics found for organization {organization['login']}"
            )
            return

        response_data = response.json()
        if not (download_links := response_data["download_links"]):
            logger.info(
                f"No usage metrics found for organization {organization['login']}"
            )
            return

        logger.info(
            f"Received {len(download_links)} report download links for organization {organization['login']} "
            f"covering {response_data['report_start_day']} to {response_data['report_end_day']}"
        )

        async for batch in self._download_and_yield_reports(download_links):
            yield batch

    async def fetch_organization_usage_metrics(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for organizations_batch in self.get_organizations():
            for organization in organizations_batch:
                async for reports in self.get_organization_usage_metrics(organization):
                    day_totals = [
                        day
                        for report in reports
                        if report and "day_totals" in report
                        for day in report["day_totals"]
                    ]
                    if not day_totals:
                        continue

                    self._enrich_metrics_with_organization(
                        day_totals, organization, record_date_key="day"
                    )
                    yield day_totals

    async def _fetch_report_from_signed_url(
        self, signed_url: str
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        logger.debug("Fetching report from signed URL")
        try:
            async for batch in self._stream_ndjson_report_in_batches(signed_url):
                yield batch
        except httpx.HTTPError as e:
            logger.error(f"HTTP error fetching report from signed URL: {e}")
            raise

    async def _stream_ndjson_report_in_batches(
        self, signed_url: str
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Streams an NDJSON report line by line and yields records in batches.

        Each line is parsed as it arrives from the HTTP stream and accumulated into a batch of size pagination_page_size_limit before being yielded.
        """
        logger.debug(
            f"Streaming NDJSON report in batches from signed URL: {signed_url}"
        )
        current_batch: list[dict[str, Any]] = []
        async with self._client.stream("GET", signed_url) as response:
            response.raise_for_status()

            async for raw_line in response.aiter_lines():
                stripped_line = raw_line.strip()
                if not stripped_line:
                    continue

                try:
                    record = json.loads(stripped_line)
                    current_batch.append(record)

                    if len(current_batch) >= self.pagination_page_size_limit:
                        yield current_batch
                        current_batch = []

                except json.JSONDecodeError as parse_error:
                    logger.warning(
                        f"Skipping malformed NDJSON line from {signed_url}: {parse_error}"
                    )

        if current_batch:
            yield current_batch

    async def _get_users_usage_metrics(
        self, organization: dict[str, Any]
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Fetch the Copilot 28-day users usage manifest for an organization,
        download report files from the returned signed URLs, and yield report
        records in batches.
        """

        org_login = organization.get("login")
        if not org_login:
            logger.warning(f"Skipping organization without login: {organization}")
            return

        url = self._resolve_route_params(
            GithubEndpoints.COPILOT_USERS_USAGE_METRICS_28_DAY.value,
            {"org": org_login},
        )
        response = await self._send_api_request(
            "get",
            url,
            ignore_status_code=[self.forbidden_status_code],
        )

        if not response:
            logger.info(f"No users usage metrics found for organization {org_login}")
            return

        response_data = response.json()
        download_links = response_data.get("download_links", [])
        if not download_links:
            logger.info(
                f"No users usage metrics download links found for organization {org_login}"
            )
            return

        report_start_day = response_data.get("report_start_day", "unknown")
        report_end_day = response_data.get("report_end_day", "unknown")
        logger.info(
            f"Received {len(download_links)} user activity report download links for organization {org_login} "
            f"covering {report_start_day} to {report_end_day}"
        )
        async for batch in self._download_and_yield_reports_safe(
            download_links, context=f"organization {org_login}"
        ):
            yield batch

    async def fetch_users_usage_metrics(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Fetch the Copilot 28-day users usage reports for all organizations and
        yield enriched report records in batches.
        """
        async for organizations_batch in self.get_organizations():
            for organization in organizations_batch:
                async for reports in self._get_users_usage_metrics(organization):
                    if not reports:
                        logger.info(
                            f"No user activity metrics found for organization {organization['login']}"
                        )
                        continue

                    yield [
                        {**record, "__organization": organization} for record in reports
                    ]

    async def _get_enterprise_usage_metrics(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Fetches the 28-day enterprise-level usage manifest and downloads metrics."""
        enterprise = self._get_required_enterprise_slug()
        logger.info(f"Fetching enterprise metrics download links for {enterprise}")
        url = self._resolve_route_params(
            GithubEndpoints.COPILOT_ENTERPRISE_METRICS_28_DAY.value,
            {"enterprise": enterprise},
        )
        response = await self._send_api_request(
            "get",
            url,
            ignore_status_code=[self.forbidden_status_code],
        )

        if not response:
            logger.info(f"No usage metrics found for enterprise {enterprise}")
            return

        response_data = response.json()
        download_links = response_data.get("download_links", [])
        if not download_links:
            logger.info(
                f"No usage metrics download links found for enterprise {enterprise}"
            )
            return

        logger.info(
            f"Received {len(download_links)} report download links for enterprise "
            f"{enterprise} covering {response_data.get('report_start_day')} "
            f"to {response_data.get('report_end_day')}"
        )

        async for batch in self._download_and_yield_reports(download_links):
            yield batch

    async def fetch_enterprise_usage_metrics(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Fetch enterprise-level Copilot usage metrics, extract ``day_totals``,
        and enrich each record with an ``__enterprise`` key.
        """
        enterprise = self._get_required_enterprise_slug()
        enterprise_context = {"slug": enterprise}

        async for reports in self._get_enterprise_usage_metrics():
            day_totals = [
                day
                for report in reports
                if report and "day_totals" in report
                for day in report["day_totals"]
            ]
            if not day_totals:
                continue

            for metric in day_totals:
                metric["__enterprise"] = enterprise_context

            yield day_totals

    async def _get_enterprise_users_usage_metrics(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Fetches the 28-day enterprise-level users usage manifest and downloads reports."""
        enterprise = self._get_required_enterprise_slug()
        logger.info(f"Fetching enterprise user metrics download links for {enterprise}")
        url = self._resolve_route_params(
            GithubEndpoints.COPILOT_ENTERPRISE_USERS_USAGE_METRICS_28_DAY.value,
            {"enterprise": enterprise},
        )
        response = await self._send_api_request(
            "get",
            url,
            ignore_status_code=[self.forbidden_status_code],
        )

        if not response:
            logger.info(f"No users usage metrics found for enterprise {enterprise}")
            return

        response_data = response.json()
        download_links = response_data.get("download_links", [])
        if not download_links:
            logger.info(
                f"No users usage metrics download links found for enterprise {enterprise}"
            )
            return

        logger.info(
            f"Received {len(download_links)} user activity report download links for "
            f"enterprise {enterprise} covering "
            f"{response_data.get('report_start_day')} to {response_data.get('report_end_day')}"
        )

        async for batch in self._download_and_yield_reports_safe(
            download_links, context=f"enterprise {enterprise}"
        ):
            yield batch

    async def fetch_enterprise_users_usage_metrics(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Fetch enterprise-level Copilot user usage metrics and enrich each
        record with an ``__enterprise`` key.
        """
        enterprise = self._get_required_enterprise_slug()
        enterprise_context = {"slug": enterprise}

        async for reports in self._get_enterprise_users_usage_metrics():
            if not reports:
                logger.info(
                    f"No user activity metrics found for enterprise {enterprise}"
                )
                continue

            yield [{**record, "__enterprise": enterprise_context} for record in reports]

    async def _download_and_yield_reports(
        self, download_links: list[str]
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Download signed-URL reports and yield fixed-size batches."""
        for signed_urls_batch in batched(
            download_links, self.pagination_page_size_limit
        ):
            tasks = [
                self._fetch_report_from_signed_url(signed_url)
                for signed_url in signed_urls_batch
            ]
            async for report_stream in stream_async_iterators_tasks(*tasks):
                yield report_stream

    async def _download_and_yield_reports_safe(
        self, download_links: list[str], context: str
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Download signed-URL reports with per-URL failure isolation.

        Failed URLs are logged as warnings and skipped — one inaccessible
        signed URL does not abort the remaining report downloads.
        """
        for signed_urls_batch in batched(
            download_links, self.pagination_page_size_limit
        ):
            for signed_url in signed_urls_batch:
                try:
                    async for batch in self._fetch_report_from_signed_url(signed_url):
                        yield batch
                except Exception as e:
                    logger.warning(
                        f"Failed to fetch Copilot usage report for {context} "
                        f"from signed URL {signed_url}: {e}"
                    )

    async def _get_paginated_data(
        self,
        url: str,
        ignore_status_code: list[int] | None = None,
        params: dict[str, Any] | None = None,
        response_key: str | None = None,
        raise_if_unavailable: bool = False,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Follows ``Link: rel="next"`` pages. With ``response_key``, the body is an
        object and the items are read from that key; an empty list ends paging.
        With ``raise_if_unavailable``, a 404 or an ignored status code raises
        ``ResourceUnavailableError`` instead of ending paging quietly.
        """
        while True:
            request_params = {**(params or {}), **self._build_params(url)}
            response = await self._send_api_request(
                method="get",
                path=url,
                params=request_params,
                ignore_status_code=ignore_status_code,
            )
            if not response:
                if raise_if_unavailable:
                    raise ResourceUnavailableError(url)
                break
            json_data = response.json()
            if response_key:
                json_data = json_data.get(response_key) or []
                if not json_data:
                    break
            yield json_data

            link_header = (
                response.headers.get(self.pagination_header_name, "")
                if response
                else ""
            )
            match = self.NEXT_PATTERN.search(link_header)
            if not match:
                break
            url = match.group(1).replace(self.base_url, "")

    async def send_api_request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        ignore_status_code: list[int] | None = None,
    ) -> list[dict[str, Any]]:
        response = await self._send_api_request(
            method, path, params, data, ignore_status_code
        )
        return response.json() if response else []

    async def _send_api_request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        ignore_status_code: list[int] | None = None,
        raise_not_found: bool = False,
        extensions: dict[str, Any] | None = None,
    ) -> httpx.Response | None:
        url = self._build_url(path)
        logger.debug(f"Sending {method} request to {url}")

        try:
            # The transport retries rate-limited responses (GitHubRetryTransport).
            response = await self._client.request(
                method=method,
                url=url,
                headers=self._headers,
                params=params,
                json=data,
                extensions=extensions,
            )
            response.raise_for_status()
            return response

        except httpx.HTTPStatusError as e:
            if is_rate_limit_response(e.response):
                # Never ignore it as "no access": that would drop the data.
                logger.error(
                    f"GitHub rate limit still exceeded after retries for {method} "
                    f"request to {path}: {e}"
                )
                raise

            if e.response.status_code == 404 and not raise_not_found:
                logger.info(
                    f"Resource not found at {url} for the following params {params}"
                )
                return None

            if ignore_status_code and e.response.status_code in ignore_status_code:
                logger.warning(
                    f"Ignoring status code {e.response.status_code} for {method} request "
                    f"to {path}: {e.response.text[:200]}"
                )
                return None

            logger.error(f"HTTP status error for {method} request to {path}: {e}")
            raise

        except httpx.HTTPError as e:
            logger.error(f"HTTP error for {method} request to {path}: {e}")
            raise

    def _get_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"token {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _build_url(self, path: str) -> str:
        base_url = (
            self.base_url if not self.base_url.endswith("/") else self.base_url[:-1]
        )
        if path.startswith("/"):
            path = path[1:]
        return f"{base_url}/{path}"

    def _build_params(self, url: str) -> dict[str, Any]:
        base_params = {"per_page": self.pagination_page_size_limit}
        parsed_url = urlparse(url)
        if parsed_url.query:
            return {**parse_qs(parsed_url.query), **base_params}
        return base_params

    @staticmethod
    def _resolve_route_params(endpoint_template: str, params: dict[str, str]) -> str:
        """
        Replaces placeholders in the endpoint template with actual values from params.

        :param endpoint_template: The URL template containing placeholders like {organizationn}, {team}, etc.
        :param params: A dictionary mapping placeholder names to values.
        :return: A formatted string with placeholders replaced by their corresponding values.
        """
        return endpoint_template.format(**params)

    def _enrich_metrics_with_organization(
        self,
        metrics: list[dict[str, Any]],
        organization: dict[str, Any],
        record_date_key: str = "date",
    ) -> list[dict[str, Any]]:
        for metric in metrics:
            logger.info(
                f"Enriching metric of day {metric[record_date_key]} with organization {organization['login']}"
            )
            metric["__organization"] = organization
        return metrics

    async def get_repositories(
        self, organization: dict[str, Any]
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yields the organization's non-archived repositories, page by page."""
        url = self._resolve_route_params(
            GithubEndpoints.LIST_ORGANIZATION_REPOSITORIES.value,
            {"org": organization["login"]},
        )
        async for repositories in self._get_paginated_data(url, params={"type": "all"}):
            active = [repo for repo in repositories if not repo.get("archived")]
            if active:
                yield active

    async def get_user_by_id(self, user_id: int) -> dict[str, Any]:
        """
        Looks up a user by numeric ID. The Agent Tasks API only returns IDs, so
        this turns them into logins. Found users are cached until the next resync
        starts (``clear_user_cache``). A user that can't be found is returned as
        ``{"id": user_id}`` and not cached, so the next call tries again.
        """
        if user_id in self._user_cache:
            return self._user_cache[user_id]
        url = self._resolve_route_params(
            GithubEndpoints.GET_USER_BY_ID.value, {"user_id": str(user_id)}
        )
        response = await self._send_api_request(
            "get", url, ignore_status_code=[self.forbidden_status_code]
        )
        if not response:
            return {"id": user_id}
        user = response.json()
        self._user_cache[user_id] = user
        return user

    def clear_user_cache(self) -> None:
        self._user_cache.clear()

    async def _resolve_user(self, user: dict[str, Any] | None) -> dict[str, Any] | None:
        if not user or user.get("id") is None:
            return None
        return await self.get_user_by_id(user["id"])

    async def get_repository_agent_tasks(
        self, organization: dict[str, Any], repository: dict[str, Any]
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Yields a repository's Copilot cloud agent tasks (non-archived), enriched
        with ``__organization``, ``__repository`` (the repo name),
        ``__repository_object`` and ``__creator``. Raises
        ``ResourceUnavailableError`` when the API answers 403 or 404 for the repo.
        """
        url = self._resolve_route_params(
            GithubEndpoints.LIST_REPOSITORY_AGENT_TASKS.value,
            {"owner": organization["login"], "repo": repository["name"]},
        )
        async for tasks in self._get_paginated_data(
            url,
            ignore_status_code=[self.forbidden_status_code],
            params={"sort": "updated_at", "direction": "desc"},
            response_key="tasks",
            raise_if_unavailable=True,
        ):
            for task in tasks:
                await self.enrich_agent_task(task, organization, repository)
            yield tasks

    async def enrich_agent_task(
        self,
        task: dict[str, Any],
        organization: dict[str, Any],
        repository: dict[str, Any],
    ) -> dict[str, Any]:
        """Adds the ``__`` keys that the ``copilot-agent-task`` kind has. May look up the creator."""
        task["__organization"] = organization
        task["__repository"] = repository["name"]
        task["__repository_object"] = repository
        task["__creator"] = await self._resolve_user(task.get("creator"))
        return task

    async def get_agent_task_sessions(
        self, organization: dict[str, Any], repository: dict[str, Any], task_id: str
    ) -> list[dict[str, Any]]:
        """
        Fetches one task's detail and returns its ``sessions[]``. The task was
        just listed, so a 403 here is unexpected and raises; a 404 means the task
        was deleted since, and its sessions are skipped.
        """
        task = await self.get_agent_task(organization, repository, task_id)
        if task is None:
            logger.warning(
                f"Copilot agent task {task_id} in {organization['login']}/"
                f"{repository['name']} was not found; skipping its sessions"
            )
            return []
        return task.get("sessions") or []

    async def get_agent_task(
        self,
        organization: dict[str, Any],
        repository: dict[str, Any],
        task_id: str,
        skip_retry: bool = False,
    ) -> dict[str, Any] | None:
        """Returns a task's detail with its ``sessions``, not enriched, or None on a 404."""
        url = self._resolve_route_params(
            GithubEndpoints.GET_REPOSITORY_AGENT_TASK.value,
            {
                "owner": organization["login"],
                "repo": repository["name"],
                "task_id": task_id,
            },
        )
        # Passed only when set: the resync path calls with the defaults.
        options: dict[str, Any] = (
            {"extensions": {SKIP_RETRY_EXTENSION_KEY: True}} if skip_retry else {}
        )
        response = await self._send_api_request("get", url, **options)
        return response.json() if response else None

    async def enrich_task_sessions(self, task: dict[str, Any]) -> list[dict[str, Any]]:
        """The sessions of an enriched task, in the ``copilot-agent-session`` kind's shape."""
        return [
            await self._enrich_session(session, task)
            for session in task.get("sessions") or []
        ]

    async def get_repository(
        self, organization: dict[str, Any], name: str
    ) -> dict[str, Any] | None:
        """Returns one repository of the organization, or None on a 404."""
        url = self._resolve_route_params(
            GithubEndpoints.GET_REPOSITORY.value,
            {"owner": organization["login"], "repo": name},
        )
        response = await self._send_api_request("get", url)
        return response.json() if response else None

    async def create_agent_task(
        self,
        organization: dict[str, Any],
        repository: dict[str, Any],
        body: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Starts a Copilot cloud agent task and returns GitHub's response body,
        not enriched. Makes exactly one attempt, and raises
        ``httpx.HTTPStatusError`` for every error status, including 404.
        """
        url = self._resolve_route_params(
            GithubEndpoints.LIST_REPOSITORY_AGENT_TASKS.value,
            {"owner": organization["login"], "repo": repository["name"]},
        )
        # A second attempt could start a second paid task. The 404 body can say
        # that the custom agent doesn't exist, so it must reach the caller.
        response = await self._send_api_request(
            "post",
            url,
            data=body,
            raise_not_found=True,
            extensions={SKIP_RETRY_EXTENSION_KEY: True},
        )
        # With raise_not_found and no ignored codes, errors raise instead.
        assert response is not None
        return response.json()

    async def find_pull_request_url(
        self,
        organization: dict[str, Any],
        repository: dict[str, Any],
        head_ref: str,
        pull_id: int,
    ) -> str | None:
        """Best effort: the ``html_url`` of the PR from ``head_ref`` whose ``id`` is ``pull_id``."""
        url = self._resolve_route_params(
            GithubEndpoints.LIST_PULL_REQUESTS.value,
            {"owner": organization["login"], "repo": repository["name"]},
        )
        try:
            # skip_retry: a PR link isn't worth an hour's wait for the rate limit.
            response = await self._send_api_request(
                "get",
                url,
                params={"head": f"{organization['login']}:{head_ref}", "state": "all"},
                extensions={SKIP_RETRY_EXTENSION_KEY: True},
            )
        except httpx.HTTPError as e:
            logger.warning(
                f"Could not look up the pull request of branch {head_ref} in "
                f"{organization['login']}/{repository['name']}: {e}"
            )
            return None
        if not response:
            return None
        return next(
            (pull["html_url"] for pull in response.json() if pull["id"] == pull_id),
            None,
        )

    async def _iterate_repositories(
        self,
    ) -> AsyncGenerator[tuple[dict[str, Any], dict[str, Any]], None]:
        organization = await self.get_organization()
        async for repositories in self.get_repositories(organization):
            for repository in repositories:
                yield organization, repository

    async def _list_agent_tasks(self) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Lists every repository's tasks. A repo the API answers with 403 or 404
        is skipped, unless every repo is: then the token can't read the Agent
        Tasks API at all, and this raises instead of returning nothing.
        """
        read_repositories = 0
        skipped_repositories = 0
        async for organization, repository in self._iterate_repositories():
            try:
                async for tasks in self.get_repository_agent_tasks(
                    organization, repository
                ):
                    yield tasks
            except ResourceUnavailableError:
                skipped_repositories += 1
                logger.warning(
                    f"Skipping Copilot agent tasks of {organization['login']}/"
                    f"{repository['name']}: the API answered 403 or 404"
                )
                continue
            read_repositories += 1

        if skipped_repositories and not read_repositories:
            raise AgentTasksAccessError(
                f"The Agent Tasks API answered 403 or 404 for all "
                f"{skipped_repositories} repositories. Check that the token has "
                "the repository permission 'Agent tasks: Read'."
            )

    @cache_iterator_result()
    async def _list_agent_tasks_cached(
        self,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        async for tasks in self._list_agent_tasks():
            yield tasks

    async def fetch_copilot_agent_tasks(
        self, share_across_kinds: bool = False
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Yields every repository's Copilot agent tasks, from the list call only.

        With ``share_across_kinds``, the listing is cached for the rest of the
        resync (Ocean clears its cache when a resync starts), so the task and
        session kinds list the repositories once between them. Use it only when
        the resync syncs both kinds; otherwise nothing reads the cache.
        """
        tasks_iterator = (
            self._list_agent_tasks_cached()
            if share_across_kinds
            else self._list_agent_tasks()
        )
        async for tasks in tasks_iterator:
            yield tasks

    async def fetch_copilot_agent_sessions(
        self, share_across_kinds: bool = False
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Yields the sessions of every repository's Copilot agent tasks. Sessions only
        come with the task detail call, so this makes one call per task that has
        sessions. ``share_across_kinds`` is passed to ``fetch_copilot_agent_tasks``.
        """
        async for tasks in self.fetch_copilot_agent_tasks(share_across_kinds):
            batch: list[dict[str, Any]] = []
            for task in tasks:
                if not task.get("session_count"):
                    continue
                sessions = await self.get_agent_task_sessions(
                    task["__organization"], task["__repository_object"], task["id"]
                )
                batch.extend(
                    [await self._enrich_session(session, task) for session in sessions]
                )
            if batch:
                yield batch

    async def _enrich_session(
        self, session: dict[str, Any], task: dict[str, Any]
    ) -> dict[str, Any]:
        return {
            **session,
            "__task": {
                key: value
                for key, value in task.items()
                if not key.startswith("__") and key != "sessions"
            },
            "__organization": task["__organization"],
            "__repository": task["__repository"],
            "__repository_object": task["__repository_object"],
            "__user": await self._resolve_user(session.get("user")),
            "__duration_seconds": self._duration_seconds(session),
        }

    @staticmethod
    def _duration_seconds(session: dict[str, Any]) -> float | None:
        """``completed_at - created_at`` in seconds, or None while the session is open."""
        created_at = session.get("created_at")
        completed_at = session.get("completed_at")
        if not created_at or not completed_at:
            return None
        try:
            # fromisoformat drops digits past microseconds, which the API sends.
            duration = datetime.fromisoformat(completed_at) - datetime.fromisoformat(
                created_at
            )
        except ValueError:
            logger.warning(
                f"Could not parse timestamps of Copilot agent session {session.get('id')}"
            )
            return None
        return round(duration.total_seconds(), 3)
