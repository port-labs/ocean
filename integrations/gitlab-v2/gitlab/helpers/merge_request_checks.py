from collections.abc import Sequence
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from pydantic.v1 import BaseModel, Extra, Field

if TYPE_CHECKING:
    from integration import GitlabMergeRequestSelector


class ChecksStatus(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    PENDING = "pending"
    UNKNOWN = "unknown"
    NONE = "none"


_SUCCESS_STATUSES = frozenset({"success", "skipped"})
_FAILURE_STATUSES = frozenset({"failed", "canceled"})
_PENDING_STATUSES = frozenset(
    {
        "created",
        "waiting_for_resource",
        "preparing",
        "waiting_for_callback",
        "pending",
        "running",
        "canceling",
        "manual",
        "scheduled",
    }
)
# Job statuses that can block a pipeline, for the Jobs API ``scope`` filter.
BLOCKING_JOB_STATUSES = sorted(_FAILURE_STATUSES | _PENDING_STATUSES)


class GitlabCiStatus(BaseModel):
    status: str

    class Config:
        extra = Extra.allow

    @property
    def checks_status(self) -> ChecksStatus:
        status = self.status.lower()
        if status in _SUCCESS_STATUSES:
            return ChecksStatus.SUCCESS
        if status in _FAILURE_STATUSES:
            return ChecksStatus.FAILURE
        if status in _PENDING_STATUSES:
            return ChecksStatus.PENDING
        return ChecksStatus.UNKNOWN


class GitlabHeadPipeline(GitlabCiStatus):
    id: int
    project_id: int


class GitlabPipelineJob(GitlabCiStatus):
    name: str
    allow_failure: bool = False


class MergeRequestChecksSummary(BaseModel):
    checks_status: ChecksStatus
    required_checks_failing: list[str] | None = Field(default_factory=list)
    required_checks_pending: list[str] | None = Field(default_factory=list)
    pipeline_id: int | None = None
    pipeline_status: str | None = None

    class Config:
        use_enum_values = True

    @classmethod
    def from_pipeline(
        cls,
        pipeline: GitlabHeadPipeline | None,
        jobs: Sequence[GitlabPipelineJob] | None = None,
    ) -> "MergeRequestChecksSummary":
        if pipeline is None:
            return cls(checks_status=ChecksStatus.NONE)
        # Without jobs, only a successful pipeline tells us that no check blocks it.
        if jobs is None and pipeline.checks_status != ChecksStatus.SUCCESS:
            failing, pending = None, None
        else:
            failing = _required_job_names(jobs or [], ChecksStatus.FAILURE)
            pending = _required_job_names(jobs or [], ChecksStatus.PENDING)
        return cls(
            checks_status=pipeline.checks_status,
            required_checks_failing=failing,
            required_checks_pending=pending,
            pipeline_id=pipeline.id,
            pipeline_status=pipeline.status,
        )


def _required_job_names(
    jobs: Sequence[GitlabPipelineJob], checks_status: ChecksStatus
) -> list[str]:
    return sorted(
        {
            job.name
            for job in jobs
            if not job.allow_failure and job.checks_status == checks_status
        }
    )


def parse_head_pipeline(merge_request: dict[str, Any]) -> GitlabHeadPipeline | None:
    pipeline = merge_request.get("head_pipeline")
    if not isinstance(pipeline, dict):
        return None
    return GitlabHeadPipeline.parse_obj(pipeline)


def should_fetch_head_detail_on_resync(
    merge_request: dict[str, object],
    selector: "GitlabMergeRequestSelector",
) -> bool:
    if not selector.enrich_with_head_checks:
        return False
    state = str(merge_request.get("state") or "").lower()
    return state == "opened"


def attach_checks_summary(
    merge_request: dict[str, Any],
    pipeline_jobs: Sequence[GitlabPipelineJob] | None = None,
) -> None:
    summary = MergeRequestChecksSummary.from_pipeline(
        parse_head_pipeline(merge_request), pipeline_jobs
    )
    merge_request["__checksSummary"] = summary.dict()
