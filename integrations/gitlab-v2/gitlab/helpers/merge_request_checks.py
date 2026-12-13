from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from integration import GitlabMergeRequestSelector


def merge_request_enrichment_enabled(selector: "GitlabMergeRequestSelector") -> bool:
    return (
        selector.enrich_with_commits
        or selector.enrich_with_review_discussion
        or selector.enrich_with_head_checks
    )


def should_fetch_head_detail_on_resync(
    merge_request: dict[str, object],
    selector: "GitlabMergeRequestSelector",
) -> bool:
    if not selector.enrich_with_head_checks:
        return False
    state = str(merge_request.get("state") or "").lower()
    return state == "opened"


def attach_checks_summary(merge_request: dict[str, Any]) -> None:
    """Derive factory-oriented check fields from ``head_pipeline`` when present."""
    pipeline = merge_request.get("head_pipeline")
    if not isinstance(pipeline, dict):
        merge_request["__checksSummary"] = None
        return

    status = str(pipeline.get("status") or "").lower()
    checks_status = _pipeline_to_checks_status(status)
    name = pipeline.get("name") or pipeline.get("id")
    check_name = str(name) if name is not None else "pipeline"

    failing: list[str] = []
    pending: list[str] = []
    if checks_status == "failure":
        failing = [check_name]
    elif checks_status == "pending":
        pending = [check_name]

    merge_request["__checksSummary"] = {
        "checks_status": checks_status,
        "required_checks_failing": failing,
        "required_checks_pending": pending,
        "pipeline_id": pipeline.get("id"),
        "pipeline_status": pipeline.get("status"),
    }


def _pipeline_to_checks_status(status: str) -> str:
    """Map GitLab pipeline ``status`` to factory ``checks_status``.

    GitLab documents ``status`` as one of: created, waiting_for_resource,
    preparing, waiting_for_callback, pending, running, success, failed,
    canceling, canceled, skipped, manual, scheduled (see Pipelines API).
    """
    match status:
        case "success":
            return "success"
        case "failed" | "canceled" | "skipped":
            return "failure"
        case (
            "created"
            | "waiting_for_resource"
            | "preparing"
            | "waiting_for_callback"
            | "pending"
            | "running"
            | "canceling"
            | "manual"
            | "scheduled"
        ):
            return "pending"
        case _:
            return "unknown"
