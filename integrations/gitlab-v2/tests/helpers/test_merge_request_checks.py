import pytest

from gitlab.helpers.merge_request_checks import (
    _pipeline_to_checks_status,
    merge_request_enrichment_enabled,
    should_fetch_head_detail_on_resync,
)
from integration import GitlabMergeRequestSelector


def test_merge_request_enrichment_enabled_from_selector_flags() -> None:
    selector = GitlabMergeRequestSelector.parse_obj(
        {
            "query": "true",
            "enrichWithCommits": True,
            "enrichWithHeadChecks": True,
        }
    )
    assert merge_request_enrichment_enabled(selector) is True


@pytest.mark.parametrize(
    ("gitlab_status", "checks_status"),
    [
        ("success", "success"),
        ("failed", "failure"),
        ("canceled", "failure"),
        ("skipped", "failure"),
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


def test_pipeline_to_checks_status_unknown_for_empty_or_unlisted() -> None:
    assert _pipeline_to_checks_status("") == "unknown"
    assert _pipeline_to_checks_status("passed") == "unknown"


def test_head_detail_only_for_open_on_resync() -> None:
    selector = GitlabMergeRequestSelector.parse_obj(
        {"query": "true", "enrichWithHeadChecks": True}
    )
    assert should_fetch_head_detail_on_resync({"state": "opened"}, selector)
    assert not should_fetch_head_detail_on_resync({"state": "merged"}, selector)
