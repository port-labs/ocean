import pytest

from gitlab.helpers.merge_request_checks import (
    GitlabCiStatus,
    GitlabPipelineJob,
    attach_checks_summary,
    should_fetch_head_detail_on_resync,
)
from integration import GitlabMergeRequestSelector


def test_selector_needs_enrichment_from_flags() -> None:
    selector = GitlabMergeRequestSelector.parse_obj(
        {
            "query": "true",
            "enrichWithCommits": True,
            "enrichWithHeadChecks": True,
        }
    )
    assert selector.needs_enrichment is True


@pytest.mark.parametrize(
    ("gitlab_status", "checks_status"),
    [
        ("success", "success"),
        ("failed", "failure"),
        ("canceled", "failure"),
        ("skipped", "success"),
        ("created", "pending"),
        ("waiting_for_resource", "pending"),
        ("preparing", "pending"),
        ("waiting_for_callback", "pending"),
        ("pending", "pending"),
        ("running", "pending"),
        ("canceling", "pending"),
        ("manual", "pending"),
        ("scheduled", "pending"),
    ],
)
def test_checks_status_maps_gitlab_documented_values(
    gitlab_status: str, checks_status: str
) -> None:
    assert GitlabCiStatus(status=gitlab_status).checks_status == checks_status


def test_attach_checks_summary_skipped_pipeline_is_success() -> None:
    merge_request: dict[str, object] = {
        "head_pipeline": {"id": 42, "project_id": 123, "status": "skipped"},
    }
    attach_checks_summary(merge_request)
    summary = merge_request["__checksSummary"]
    assert isinstance(summary, dict)
    assert summary["checks_status"] == "success"
    assert summary["required_checks_failing"] == []
    assert summary["required_checks_pending"] == []


@pytest.mark.parametrize("gitlab_status", ["", "passed"])
def test_checks_status_unknown_for_empty_or_unlisted(gitlab_status: str) -> None:
    assert GitlabCiStatus(status=gitlab_status).checks_status == "unknown"


def test_head_detail_only_for_open_on_resync() -> None:
    selector = GitlabMergeRequestSelector.parse_obj(
        {"query": "true", "enrichWithHeadChecks": True}
    )
    assert should_fetch_head_detail_on_resync({"state": "opened"}, selector)
    assert not should_fetch_head_detail_on_resync({"state": "merged"}, selector)


def test_attach_checks_summary_without_head_pipeline_is_none() -> None:
    # Arrange
    merge_request: dict[str, object] = {"iid": 2}

    # Act
    attach_checks_summary(merge_request)

    # Assert
    summary = merge_request["__checksSummary"]
    assert isinstance(summary, dict)
    assert type(summary["checks_status"]) is str
    assert summary == {
        "checks_status": "none",
        "required_checks_failing": [],
        "required_checks_pending": [],
        "pipeline_id": None,
        "pipeline_status": None,
    }


def test_attach_checks_summary_names_required_failing_and_pending_jobs() -> None:
    # Arrange
    merge_request: dict[str, object] = {
        "head_pipeline": {"id": 42, "project_id": 123, "status": "failed"},
    }
    jobs = [
        GitlabPipelineJob(name="unit-tests", status="failed"),
        GitlabPipelineJob(name="lint", status="canceled"),
        GitlabPipelineJob(name="flaky-e2e", status="failed", allow_failure=True),
        GitlabPipelineJob(name="deploy-review", status="manual"),
        GitlabPipelineJob(name="optional-deploy", status="manual", allow_failure=True),
        GitlabPipelineJob(name="downstream", status="running"),
        GitlabPipelineJob(name="build", status="success"),
        GitlabPipelineJob(name="docs", status="skipped"),
        GitlabPipelineJob.parse_obj({"name": "rspec 1/2", "status": "failed"}),
    ]

    # Act
    attach_checks_summary(merge_request, jobs)

    # Assert
    assert merge_request["__checksSummary"] == {
        "checks_status": "failure",
        "required_checks_failing": ["lint", "rspec 1/2", "unit-tests"],
        "required_checks_pending": ["deploy-review", "downstream"],
        "pipeline_id": 42,
        "pipeline_status": "failed",
    }


def test_attach_checks_summary_dedupes_job_names() -> None:
    # Arrange
    merge_request: dict[str, object] = {
        "head_pipeline": {"id": 7, "project_id": 123, "status": "running"}
    }
    jobs = [
        GitlabPipelineJob(name="test", status="pending"),
        GitlabPipelineJob(name="test", status="running"),
    ]

    # Act
    attach_checks_summary(merge_request, jobs)

    # Assert
    summary = merge_request["__checksSummary"]
    assert isinstance(summary, dict)
    assert summary["checks_status"] == "pending"
    assert summary["required_checks_pending"] == ["test"]


@pytest.mark.parametrize(
    ("pipeline_status", "checks_status"),
    [("failed", "failure"), ("running", "pending"), ("passed", "unknown")],
)
def test_attach_checks_summary_without_jobs_leaves_check_lists_unknown(
    pipeline_status: str, checks_status: str
) -> None:
    # Arrange
    merge_request: dict[str, object] = {
        "head_pipeline": {"id": 42, "project_id": 123, "status": pipeline_status},
    }

    # Act
    attach_checks_summary(merge_request)

    # Assert
    summary = merge_request["__checksSummary"]
    assert isinstance(summary, dict)
    assert summary["checks_status"] == checks_status
    assert summary["required_checks_failing"] is None
    assert summary["required_checks_pending"] is None


def test_attach_checks_summary_successful_pipeline_without_jobs_has_empty_lists() -> (
    None
):
    # Arrange
    merge_request: dict[str, object] = {
        "head_pipeline": {"id": 42, "project_id": 123, "status": "success"},
    }

    # Act
    attach_checks_summary(merge_request)

    # Assert
    summary = merge_request["__checksSummary"]
    assert isinstance(summary, dict)
    assert summary["checks_status"] == "success"
    assert summary["required_checks_failing"] == []
    assert summary["required_checks_pending"] == []
