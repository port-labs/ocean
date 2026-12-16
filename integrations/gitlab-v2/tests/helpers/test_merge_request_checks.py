import pytest

from gitlab.helpers.merge_request_checks import (
    _pipeline_to_checks_status,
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
def test_pipeline_to_checks_status_gitlab_documented_values(
    gitlab_status: str, checks_status: str
) -> None:
    assert _pipeline_to_checks_status(gitlab_status) == checks_status


def test_attach_checks_summary_skipped_pipeline_is_success() -> None:
    merge_request: dict[str, object] = {
        "head_pipeline": {"id": 42, "status": "skipped"},
    }
    attach_checks_summary(merge_request)
    summary = merge_request["__checksSummary"]
    assert isinstance(summary, dict)
    assert summary["checks_status"] == "success"
    assert summary["required_checks_failing"] == []
    assert summary["required_checks_pending"] == []


def test_pipeline_to_checks_status_unknown_for_empty_or_unlisted() -> None:
    assert _pipeline_to_checks_status("") == "unknown"
    assert _pipeline_to_checks_status("passed") == "unknown"


def test_head_detail_only_for_open_on_resync() -> None:
    selector = GitlabMergeRequestSelector.parse_obj(
        {"query": "true", "enrichWithHeadChecks": True}
    )
    assert should_fetch_head_detail_on_resync({"state": "opened"}, selector)
    assert not should_fetch_head_detail_on_resync({"state": "merged"}, selector)
