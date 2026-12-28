from types import SimpleNamespace
from typing import Any
from collections.abc import Callable
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from pydantic.v1 import BaseModel
from port_ocean.core.probe import ProbeContext

from gitlab.clients.probe_models import ProbeGroup, ProbeProject

BASE_URL = "https://gitlab.example.com/api/v4"

ALL_KINDS = [
    "branch",
    "deployment",
    "file",
    "folder",
    "group",
    "group-with-members",
    "issue",
    "job",
    "member",
    "merge-request",
    "pipeline",
    "plugin",
    "project",
    "project-with-members",
    "release",
    "skill",
    "tag",
]
# kinds grouped by the single thing, besides the read_api scope, that decides them
SCOPE_ONLY_KINDS = ["project", "project-with-members"]
REPOSITORY_KINDS = ["branch", "file", "folder", "plugin", "skill", "tag"]
BUILD_KINDS = ["job", "pipeline"]
RELEASE_KINDS = ["release"]
DEPLOYMENT_KINDS = ["deployment"]
GROUP_KINDS = ["group"]
MEMBER_KINDS = ["group-with-members", "member"]
ISSUE_KINDS = ["issue"]
MERGE_REQUEST_KINDS = ["merge-request"]
PROJECT_FEATURE_KINDS = (
    REPOSITORY_KINDS + BUILD_KINDS + RELEASE_KINDS + DEPLOYMENT_KINDS
)
GROUP_LEVEL_KINDS = GROUP_KINDS + MEMBER_KINDS + ISSUE_KINDS + MERGE_REQUEST_KINDS

SAMPLE_PROJECT = {
    "id": 1,
    "repository_access_level": "enabled",
    "releases_access_level": "enabled",
    "builds_access_level": "private",
    "environments_access_level": "enabled",
}
PERSONAL_PROJECT = {
    **SAMPLE_PROJECT,
    "id": 7,
    "path_with_namespace": "jane/app",
    "namespace": {"id": 5, "kind": "user", "full_path": "jane"},
}
SAMPLE_GROUP_ID = 2
SAMPLE_GROUP = {"id": SAMPLE_GROUP_ID, "full_path": "acme", "parent_id": None}


def http_status_error(
    status_code: int,
    path: str = "projects",
    headers: dict[str, str] | None = None,
) -> Exception:
    request = httpx.Request("GET", f"{BASE_URL}/{path}")
    return httpx.HTTPStatusError(
        f"HTTP {status_code}",
        request=request,
        response=httpx.Response(status_code, request=request, headers=headers),
    )


def request_error() -> Exception:
    return httpx.ConnectError(
        "connection failed",
        request=httpx.Request("GET", f"{BASE_URL}/projects"),
    )


RESPONSE_MODELS: dict[str, type[BaseModel]] = {
    "list_member_groups": ProbeGroup,
    "list_group_projects_sample": ProbeProject,
    "list_member_projects_sample": ProbeProject,
}


def make_client(**overrides: Any) -> SimpleNamespace:
    """A GitLabClient stand-in whose probe calls return a sample, or raise when
    given an exception."""

    def call(name: str, outcome: Any) -> AsyncMock:
        if isinstance(outcome, Exception):
            return AsyncMock(side_effect=outcome)
        # like the real client, turn the API's JSON into models
        if name in RESPONSE_MODELS:
            outcome = [RESPONSE_MODELS[name].parse_obj(item) for item in outcome]
        return AsyncMock(return_value=outcome)

    defaults: dict[str, Any] = {
        "list_member_groups": [SAMPLE_GROUP],
        "list_group_projects_sample": [SAMPLE_PROJECT],
        "list_member_projects_sample": [PERSONAL_PROJECT],
        "list_group_members_sample": [],
        "list_group_issues_sample": [],
        "list_group_merge_requests_sample": [],
    }
    defaults.update(overrides)
    return SimpleNamespace(
        **{name: call(name, outcome) for name, outcome in defaults.items()}
    )


@pytest.fixture
def probe_context() -> ProbeContext:
    context = ProbeContext()
    context.reporter = MagicMock()
    context.reporter.report = AsyncMock()
    context.available_kinds = list(ALL_KINDS)
    return context


@pytest.fixture
def set_client(monkeypatch: pytest.MonkeyPatch) -> Callable[..., SimpleNamespace]:
    def _set(**overrides: Any) -> SimpleNamespace:
        client = make_client(**overrides)
        monkeypatch.setattr("gitlab.probe.probe.create_gitlab_client", lambda: client)
        return client

    return _set
