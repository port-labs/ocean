from datetime import datetime, timedelta, UTC
from itertools import batched
from typing import Any

import httpx
from loguru import logger
from pydantic.v1 import BaseModel, Field
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.utils.async_http import http_async_client

from gcp_core.cache import cache_coroutine_result
from gcp_core.search.resource_searches import search_all_projects
from gcp_core.utils import _get_oauth_token

ENTRIES_LIST_URL = "https://logging.googleapis.com/v2/entries:list"

ENTRIES_FIELD_MASK = "entries/logName,nextPageToken"
LOGGING_READ_SCOPE = "https://www.googleapis.com/auth/logging.read"
ACTIVE_PROJECTS_QUERY = "state:ACTIVE"

# entries.list documents a maximum of 100 resource names per request, and a quota of
# 60 requests per minute per calling project and per user, raisable to 200:
# https://cloud.google.com/logging/docs/reference/v2/rest/v2/entries/list
# https://cloud.google.com/logging/quotas
MAX_PROJECTS_PER_REQUEST = 100

# The `reason` Cloud Logging returns with a 400 when a query resolves more than 200 log
# views, a limit that cannot be raised. How many views a project resolves depends on its
# sink routing, so a batch under MAX_PROJECTS_PER_REQUEST can still exceed it.
TOO_MANY_VIEWS_REASON = "QUERY_TOO_MANY_RESOLVED_LOG_VIEWS"

# The documented default is 50 and no maximum is documented; 1000 and 5000 were both
# accepted against the live API, so this is a conservative choice rather than a limit.
ENTRIES_PAGE_SIZE = 1000

ENTRIES_REQUEST_TIMEOUT = 120.0

CURSOR_OVERLAP = timedelta(minutes=5)

AUDIT_LOG_IDS = (
    "cloudaudit.googleapis.com/activity",
    "cloudaudit.googleapis.com/system_event",
)


class Project(BaseModel):
    """A project as the listing yields it, under either casing it can arrive in.

    `parse_protobuf_message` takes the casing from the `preserve_api_response_case_style`
    selector of whichever block is syncing, while `search_all_projects` is cached on its
    arguments alone, so the first block to trigger the listing fixes the casing for every
    block after it. Neither spelling is therefore "the" API form, and a project carrying
    neither fails the run rather than resolving to nothing.
    """

    project_id: str = Field(alias="projectId", min_length=1)

    class Config:
        allow_population_by_field_name = True


class LogEntry(BaseModel):
    """One audit entry, carrying the only field `ENTRIES_FIELD_MASK` asks for."""

    log_name: str = Field(alias="logName")

    @property
    def project_id(self) -> str:
        """The project this entry belongs to, read off `logName`.

        `logName` is documented Required and formatted `projects/[PROJECT_ID]/logs/[LOG_ID]`,
        with a project number translated to the id, so the second segment always matches
        the listing's `project_id`. `resource.labels.project_id` would be the obvious
        field and is present on every entry measured here, but a monitored resource type
        is free to label its container differently - `compute.googleapis.com/FirewallPolicy`
        and friends carry `resource_container` instead - and a missing label would fail
        the whole sweep.
        """
        return self.log_name.split("/")[1]


class ListLogEntriesResponse(BaseModel):
    """One `entries.list` response, as narrowed by `ENTRIES_FIELD_MASK`."""

    entries: list[LogEntry] = []
    next_page_token: str | None = Field(None, alias="nextPageToken")


def build_filter(cursor: datetime) -> str:
    """The window to ask about, as a Cloud Logging filter.

    The cursor is converted to UTC before the literal `Z` is stamped on it: it comes
    back from Port through `datetime.fromisoformat` carrying whatever offset was
    echoed, and formatting a `+02:00` time as `Z` would shift the window and
    under-include.
    """
    log_ids = " OR ".join(f'log_id("{log_id}")' for log_id in AUDIT_LOG_IDS)
    window_start = (cursor - CURSOR_OVERLAP).astimezone(UTC)
    return (
        f'( {log_ids} ) AND timestamp>="{window_start.strftime("%Y-%m-%dT%H:%M:%SZ")}"'
    )


async def _get_logs_entries(
    token: str,
    resource_names: list[str],
    log_filter: str,
    page_token: str | None = None,
) -> ListLogEntriesResponse:
    body: dict[str, Any] = {
        "resourceNames": resource_names,
        "pageSize": ENTRIES_PAGE_SIZE,
        "filter": log_filter,
        "orderBy": "timestamp desc",
    }
    if page_token:
        body["pageToken"] = page_token
    response = await http_async_client.post(
        ENTRIES_LIST_URL,
        params={"fields": ENTRIES_FIELD_MASK},
        json=body,
        headers={"Authorization": f"Bearer {token}"},
        timeout=ENTRIES_REQUEST_TIMEOUT,
        extensions={"retryable": True},
    )
    response.raise_for_status()
    return ListLogEntriesResponse.parse_obj(response.json())


def _exceeds_log_views(rejection: httpx.HTTPStatusError) -> bool:
    return TOO_MANY_VIEWS_REASON in rejection.response.text


async def _get_changed_projects_in_batch(
    token: str, project_ids: list[str], log_filter: str, is_split: bool = False
) -> set[str]:
    """Which of `project_ids` have an audit entry in the window.

    A query may resolve at most 200 log views, and how many a project resolves depends
    on its sink routing, so a batch Cloud Logging rejects for that is halved and retried.
    """
    try:
        return await _scan_batch(token, project_ids, log_filter, is_split)
    except httpx.HTTPStatusError as rejection:
        if len(project_ids) == 1 or not _exceeds_log_views(rejection):
            logger.error(
                f"Cloud Logging rejected the audit sync of {len(project_ids)} "
                "project(s), so this run stops and the cursor is not advanced: "
                f"{rejection.response.text}"
            )
            raise
        middle = len(project_ids) // 2
        logger.warning(
            f"{len(project_ids)} project(s) exceed the Cloud Logging log view limit, "
            f"splitting into {middle} and {len(project_ids) - middle}"
        )
        changed: set[str] = set()
        for half in (project_ids[:middle], project_ids[middle:]):
            changed |= await _get_changed_projects_in_batch(
                token, half, log_filter, is_split=True
            )
        return changed


async def _scan_batch(
    token: str, project_ids: list[str], log_filter: str, is_split: bool
) -> set[str]:
    """Which of `project_ids` have an audit entry in the window.

    `nextPageToken` is the only end-of-results signal `entries.list` documents. A page
    shorter than `ENTRIES_PAGE_SIZE`, an empty one included, is a scan still in
    progress, so page length cannot end the batch without under-including.

    A page that accounts for a project drops it from the next request, which is what
    keeps one chatty project from costing a page-by-page read of the whole window. That
    makes a new query, so the token is dropped with it; a page that accounts for nobody
    carries the token forward instead. Exactly one of the two happens per page, so the
    batch advances on every one of them.

    "Accounted for" is intersected with the names actually asked about, which is what
    makes that guarantee hold: an id this batch did not ask about cannot shrink `unseen`,
    so treating it as progress would re-send the same request forever. It is also what
    keeps the returned set a subset of `project_ids`, so the caller's lookup back to the
    project objects cannot miss.

    A project that does not exist fails the whole request, and the run with it. One the
    service account cannot read is skipped silently in a mixed request, but a request
    naming only such projects answers 403. Splitting or narrowing can leave exactly
    those, so a 403 then ends the scan and keeps what was already seen.
    """
    unseen = set(project_ids)
    seen: set[str] = set()
    page_token: str | None = None
    page = 0

    while unseen:
        page += 1
        try:
            payload = await _get_logs_entries(
                token,
                [f"projects/{project_id}" for project_id in sorted(unseen)],
                log_filter,
                page_token,
            )
        except httpx.HTTPStatusError as rejection:
            if rejection.response.status_code == 403 and (seen or is_split):
                logger.warning(
                    f"Skipping {len(unseen)} project(s) whose logs the service account "
                    "cannot read"
                )
                break
            raise

        newly_seen = {entry.project_id for entry in payload.entries} & unseen
        seen.update(newly_seen)
        logger.debug(
            f"Audit sync page {page} read {len(payload.entries)} entries and accounted "
            f"for {len(newly_seen)} of the {len(unseen)} project(s) it asked about"
        )

        if not payload.next_page_token:
            break
        if newly_seen:
            unseen.difference_update(newly_seen)
            page_token = None
        else:
            page_token = payload.next_page_token

    return seen


@cache_coroutine_result()
async def get_changed_projects(cursor: datetime) -> list[dict[str, Any]]:
    """Which projects had audit activity since `cursor`.

    Over-including a project costs one extra re-read of its mapped kinds, which is
    idempotent. Under-including one hides the change until the next full resync, so
    the filter carries no clause that merely makes a change unlikely.
    """
    token = await _get_oauth_token(LOGGING_READ_SCOPE)
    if not token:
        raise OceanAbortException(
            f"Could not obtain a Google access token for {LOGGING_READ_SCOPE}, "
            f"so the audit sync of {ENTRIES_LIST_URL} cannot run"
        )

    projects_by_id = {
        Project.parse_obj(project).project_id: project
        async for page in search_all_projects(query=ACTIVE_PROJECTS_QUERY)
        for project in page
    }
    if not projects_by_id:
        logger.warning(
            "The service account can list no active project, so this run syncs "
            "nothing. Check resourcemanager.projects.get on the scope the integration "
            "runs in"
        )
        return []

    log_filter = build_filter(cursor)
    logger.info(
        f"Starting audit sync of {len(projects_by_id)} active project(s) "
        f"with filter {log_filter}"
    )

    changed: set[str] = set()

    for chunk in batched(projects_by_id, MAX_PROJECTS_PER_REQUEST):
        changed.update(
            await _get_changed_projects_in_batch(token, list(chunk), log_filter)
        )

    logger.info(
        f"Audit sync found activity in {len(changed)} of {len(projects_by_id)} project(s)"
    )
    return [projects_by_id[project_id] for project_id in changed]


async def get_projects_in_scope(cursor: datetime | None) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """The projects this run covers, page by page.

    `cursor` is `None` on a full resync, which covers every project the service account
    can list and streams the listing as it pages. An incremental run covers only the
    projects Cloud Audit Logs says changed since the cursor, which is one page and can
    legitimately be empty: nothing changed means nothing to fetch, which is not the same
    as fetching everything.

    The sweep is cached per cursor in `event.attributes` (`gcp_core/cache.py`), which
    lives exactly as long as the one `event_context` a run opens, so every kind of one
    run shares a single sweep.
    """
    if cursor is not None:
        yield await get_changed_projects(cursor)
        return

    listed = 0
    async for page in search_all_projects():
        listed += len(page)
        yield page

    if not listed:
        logger.warning(
            "The service account can list no project, so this resync has nothing to "
            "fetch. Check resourcemanager.projects.get on the scope the integration "
            "runs in"
        )
