"""Status of only the checks GitHub requires for merging a pull request.

GitHub's combined rollup (``statusCheckRollup``) covers every check on the head
commit, so one optional or never-settling check (for example a merge queue check) keeps
it pending forever. This module narrows it down to the required checks, optionally
minus a configurable exclusion list, the way GitHub's own merge gate sees them: a required
check is satisfied by the latest run of that name.

It holds the pure logic: reading a pull request's GraphQL node into
``PullRequestChecks`` (``parse_pull_request_node``) and reducing those to the result
(``summarize_required_checks``). Fetching the data lives in
``required_checks_enricher``.
"""

from dataclasses import dataclass
from typing import Any, Iterable, Literal, Mapping, Optional, Sequence

from wcmatch import fnmatch

CheckOutcome = Literal["success", "failure", "pending"]
# "no_required_checks" means no check is required (nothing blocks the PR on checks),
# while "unknown" means the status could not be determined.
RequiredChecksStatus = Literal["success", "failure", "pending", "no_required_checks"]
# What a pull request reports when its status could not be determined; the summary
# never holds it.
UNKNOWN_REQUIRED_CHECKS_STATUS = "unknown"


# The GraphQL field the draft check reads. ``excludeGraphqlFields`` must not remove it
# while required checks are on, or drafts could no longer be told apart.
DRAFT_GRAPHQL_FIELD = "isDraft"


def keep_draft_field(excluded_fields: Iterable[str]) -> list[str]:
    """``excludeGraphqlFields`` without the field that tells drafts apart."""
    return [field for field in excluded_fields if field != DRAFT_GRAPHQL_FIELD]


def is_eligible_for_required_checks_enrichment(
    pull_request: Mapping[str, Any],
) -> bool:
    """Whether ``includeRequiredChecksStatus`` should run for this pull request.

    Required checks are a merge gate, so they only apply to pull requests that are
    open and not drafts. The enricher applies this rule itself, so every caller (a
    resync batch, a live event, a single pull request) gets the same result.

    The check fails open: a pull request with no ``state`` or no draft flag counts as
    eligible. ``state`` is compared case-insensitively, because GraphQL returns it in
    upper case until the exporter normalizes it. ``isDraft`` (GraphQL) and ``draft``
    (REST) are both read.
    """
    state = pull_request.get("state")
    if isinstance(state, str) and state.lower() != "open":
        return False
    if pull_request.get("isDraft") is True or pull_request.get("draft") is True:
        return False
    return True


REQUIRED_CHECKS_STATUS_FIELD = "required_checks_status"
REQUIRED_CHECKS_FAILING_FIELD = "required_checks_failing"
REQUIRED_CHECKS_PENDING_FIELD = "required_checks_pending"
REQUIRED_CHECKS_SHA_FIELD = "required_checks_sha"
REQUIRED_CHECKS_FAILED_AT_FIELD = "required_checks_failed_at"

# GitHub treats these conclusions of a required check as passing.
_PASSING_CONCLUSIONS = frozenset({"SUCCESS", "NEUTRAL", "SKIPPED"})
_FAILING_STATUS_STATES = frozenset({"FAILURE", "ERROR"})


@dataclass(frozen=True)
class ObservedCheck:
    """A check reported on the head commit.

    ``started_at`` is when the check run started (or the status was created). ``None``
    means it has not started yet, which makes it the newest report of its name.
    ``completed_at`` is when the check run finished (or the status was created), and
    ``None`` while it is still running.
    """

    name: str
    outcome: CheckOutcome
    is_required: bool
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


@dataclass(frozen=True)
class RequiredChecksSummary:
    status: RequiredChecksStatus
    failing: list[str]
    pending: list[str]
    sha: Optional[str]
    failed_at: Optional[str] = None


def check_run_outcome(status: Optional[str], conclusion: Optional[str]) -> CheckOutcome:
    """Outcome of a GraphQL check run (``status`` and ``conclusion`` are uppercase enums)."""
    if status != "COMPLETED" or not conclusion:
        return "pending"
    return "success" if conclusion in _PASSING_CONCLUSIONS else "failure"


def status_context_outcome(state: Optional[str]) -> CheckOutcome:
    """Outcome of a GraphQL commit status (``state`` is an uppercase enum)."""
    if state == "SUCCESS":
        return "success"
    if state in _FAILING_STATUS_STATES:
        return "failure"
    return "pending"


# Check names are not paths (``ci/build`` is one name), so ``*`` has to cross ``/``, and
# GitHub matches them case-sensitively. wcmatch's extended globs (``@(a|b)``) keep the
# syntax of the integration's other globs.
_EXCLUSION_FLAGS = fnmatch.EXTMATCH | fnmatch.CASE | fnmatch.DOTMATCH


def _is_excluded(name: str, excluded: Iterable[str]) -> bool:
    return any(
        fnmatch.fnmatch(name, pattern, flags=_EXCLUSION_FLAGS) for pattern in excluded
    )


def _latest_reports(observations: Sequence[ObservedCheck]) -> list[ObservedCheck]:
    """The most recent reports of a check, like GitHub's merge gate.

    A re-run as a new check suite leaves the superseded run in the rollup, so folding
    every report of a name would let an old failure outlive the re-run that fixed it.
    Reports tied for the latest (e.g. two that have not started) are all returned.
    """
    latest = max((o.started_at is None, o.started_at or "") for o in observations)
    return [
        o for o in observations if (o.started_at is None, o.started_at or "") == latest
    ]


def _outcome_of(reports: Sequence[ObservedCheck]) -> CheckOutcome:
    """Outcome of reports tied for the latest: the worst one."""
    outcomes = {o.outcome for o in reports}
    if "failure" in outcomes:
        return "failure"
    return "pending" if "pending" in outcomes else "success"


def summarize_required_checks(
    *,
    expected: Sequence[str],
    observed: Sequence[ObservedCheck],
    excluded: Sequence[str],
    sha: Optional[str],
) -> RequiredChecksSummary:
    """Reduce the required check names and the reported checks to the status.

    * ``failure``: a required check failed (takes precedence over pending, so a
      consumer can react as soon as one fails).
    * ``pending``: a required check is still running, or has not been reported yet.
    * ``success``: every required check passed or was skipped.
    * ``no_required_checks``: no required check applies once ``excluded`` is applied.
    """
    reports_by_name: dict[str, list[ObservedCheck]] = {}

    # An expected check with no report yet stays an empty list, i.e. pending.
    for name in expected:
        if not _is_excluded(name, excluded):
            reports_by_name.setdefault(name, [])

    for observed_check in observed:
        if observed_check.is_required and not _is_excluded(
            observed_check.name, excluded
        ):
            reports_by_name.setdefault(observed_check.name, []).append(observed_check)

    failing: list[str] = []
    pending: list[str] = []
    failed_at: list[str] = []
    for name, reports in sorted(reports_by_name.items()):
        latest = _latest_reports(reports) if reports else []
        outcome = _outcome_of(latest) if latest else "pending"
        if outcome == "failure":
            failing.append(name)
            failed_at.extend(
                o.completed_at
                for o in latest
                if o.outcome == "failure" and o.completed_at
            )
        elif outcome == "pending":
            pending.append(name)

    status: RequiredChecksStatus
    if not reports_by_name:
        status = "no_required_checks"
    elif failing:
        status = "failure"
    elif pending:
        status = "pending"
    else:
        status = "success"
    return RequiredChecksSummary(
        status=status,
        failing=failing,
        pending=pending,
        sha=sha,
        failed_at=max(failed_at, default=None),
    )


def apply_required_checks(
    pull_request: dict[str, Any], summary: Optional[RequiredChecksSummary]
) -> None:
    """Write the summary onto the raw PR; ``None`` (unknown) sets the status to
    ``unknown`` and leaves the other fields null."""
    pull_request[REQUIRED_CHECKS_STATUS_FIELD] = (
        summary.status if summary else UNKNOWN_REQUIRED_CHECKS_STATUS
    )
    pull_request[REQUIRED_CHECKS_FAILING_FIELD] = summary.failing if summary else None
    pull_request[REQUIRED_CHECKS_PENDING_FIELD] = summary.pending if summary else None
    pull_request[REQUIRED_CHECKS_SHA_FIELD] = summary.sha if summary else None
    pull_request[REQUIRED_CHECKS_FAILED_AT_FIELD] = (
        summary.failed_at if summary else None
    )


@dataclass
class PullRequestChecks:
    sha: Optional[str]
    expected: list[str]
    observed: list[ObservedCheck]
    next_cursor: Optional[str]
    # False when any part of the data could not be trusted (a check whose
    # isRequired came back null, or checks that could not all be read).
    complete: bool = True


def parse_pull_request_node(pr_node: Mapping[str, Any]) -> PullRequestChecks:
    commit_nodes = (pr_node.get("commits") or {}).get("nodes") or []
    commit = (commit_nodes[0] if commit_nodes else {}).get("commit") or {}
    contexts = ((commit.get("statusCheckRollup") or {}).get("contexts")) or {}
    page_info = contexts.get("pageInfo") or {}

    required_contexts = ((pr_node.get("baseRef") or {}).get("refUpdateRule") or {}).get(
        "requiredStatusCheckContexts"
    ) or []

    observed: list[ObservedCheck] = []
    complete = True
    for node in contexts.get("nodes") or []:
        if not node:
            continue
        if node.get("__typename") == "CheckRun":
            name = node.get("name")
            outcome = check_run_outcome(node.get("status"), node.get("conclusion"))
            started_at = node.get("startedAt")
            completed_at = node.get("completedAt") or started_at
        else:
            name = node.get("context")
            outcome = status_context_outcome(node.get("state"))
            started_at = node.get("createdAt")
            completed_at = started_at
        if not name:
            continue
        is_required = node.get("isRequired")
        if is_required is None:
            # Treating it as optional could drop a required check that passed, and
            # treating it as required could block on an optional one: give up instead.
            complete = False
            continue
        observed.append(
            ObservedCheck(
                name=name,
                outcome=outcome,
                is_required=is_required,
                started_at=started_at,
                completed_at=completed_at if outcome != "pending" else None,
            )
        )

    return PullRequestChecks(
        sha=commit.get("oid") or pr_node.get("headRefOid"),
        expected=list(required_contexts),
        observed=observed,
        next_cursor=(
            page_info.get("endCursor") if page_info.get("hasNextPage") else None
        ),
        complete=complete,
    )
