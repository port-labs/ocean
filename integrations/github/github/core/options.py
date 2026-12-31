from datetime import datetime
from collections.abc import Sequence
from typing import Any, NotRequired, Required, TypedDict

from github.helpers.models import RepoSearchParams
from github.helpers.utils import PackageType
from pydantic.v1 import BaseModel, Field


class ListOrganizationOptions(BaseModel):
    organization: str | None = None


class SingleOrganizationOptions(TypedDict):
    organization: Required[str]


class SingleRepositoryOptions(SingleOrganizationOptions):
    name: str
    included_relations: NotRequired[dict[str, dict[str, Any]] | None]


class ListRepositoryOptions(SingleOrganizationOptions):
    """Options for listing repositories."""

    type: str
    organization_type: Required[str]
    search_params: NotRequired[RepoSearchParams | None]
    exclude_archived: NotRequired[bool]
    included_relations: NotRequired[dict[str, dict[str, Any]] | None]
    updated_since: NotRequired[datetime | None]
    pushed_since: NotRequired[datetime | None]


class RepositoryIdentifier(SingleOrganizationOptions):
    """Options for identifying a repository."""

    repo_name: Required[str]
    repo: NotRequired[dict[str, Any] | None]


class SinglePullRequestOptions(RepositoryIdentifier):
    """Options for fetching a single pull request."""

    pr_number: Required[int]
    enrich_with_first_commit: NotRequired[bool]
    exclude_graphql_fields: NotRequired[list[str]]
    include_required_checks_status: NotRequired[bool]
    excluded_required_checks: NotRequired[list[str]]
    include_comments: NotRequired[bool]
    comment_types: NotRequired[tuple[str, ...]]
    max_comments: NotRequired[int]
    include_commits: NotRequired[bool]
    include_review_and_check_status: NotRequired[bool]


class ListPullRequestOptions(RepositoryIdentifier):
    """Options for listing pull requests.

    For closed PRs exactly one cutoff drives filtering: ``updated_after`` filters by
    ``updated_at`` (days lookback); ``closed_after`` filters by ``closed_at`` (closedSinceDate).
    """

    states: Required[list[str]]
    max_results: Required[int | None]
    incremental_cursor: NotRequired[datetime | None]
    updated_after: NotRequired[datetime | None]
    closed_after: NotRequired[datetime | None]
    enrich_with_first_commit: NotRequired[bool]
    exclude_graphql_fields: NotRequired[list[str]]
    include_required_checks_status: NotRequired[bool]
    excluded_required_checks: NotRequired[list[str]]
    include_comments: NotRequired[bool]
    comment_types: NotRequired[tuple[str, ...]]
    max_comments: NotRequired[int]
    include_commits: NotRequired[bool]
    include_review_and_check_status: NotRequired[bool]


class PullRequestGraphQLOptions(BaseModel):
    enrich_with_first_commit: bool = Field(default=False)
    include_review_and_check_status: bool = Field(
        default=False,
        description=(
            "When true, reviewDecision and statusCheckRollup are selected and mapped "
            "to review_decision / checks_status."
        ),
    )
    include_required_checks_status: bool = Field(
        default=False,
        description=(
            "Whether the required checks status is read for these pull requests. "
            "It keeps `isDraft` selected, since drafts are told apart by it."
        ),
    )
    excluded_required_checks: list[str] = Field(
        default_factory=list,
        description="Names or patterns of required checks to leave out of the status.",
    )
    exclude_graphql_fields: list[str] = Field(
        default_factory=list,
        description=(
            "List of PullRequest GraphQL fields to omit from the query. "
            "Useful as a workaround for GitHub GraphQL instability around certain fields."
        ),
    )


class SingleIssueOptions(RepositoryIdentifier):
    """Options for fetching a single issue."""

    issue_number: Required[int]


class ListIssueOptions(RepositoryIdentifier):
    """Options for listing issues."""

    state: Required[str]
    labels: NotRequired[str | None]
    updated_since: NotRequired[datetime | None]


class BaseUserOptions(SingleOrganizationOptions):
    include_saml_email: NotRequired[bool]
    include_verified_domain_emails: NotRequired[bool]


class SingleUserOptions(BaseUserOptions):
    login: Required[str]


class ListUserOptions(BaseUserOptions):
    """Options for listing users."""


class SingleTeamOptions(BaseUserOptions):
    slug: Required[str]


class ListTeamOptions(BaseUserOptions):
    """Options for listing teams."""


class ListWorkflowOptions(RepositoryIdentifier):
    """Options for workflows"""


class SingleWorkflowOptions(ListWorkflowOptions):
    workflow_id: Required[str]


class ListWorkflowRunOptions(RepositoryIdentifier):
    """Options for workflow runs"""

    workflow_id: Required[int]
    max_runs: NotRequired[int | None]
    status: NotRequired[str | None]
    created: NotRequired[str | None]
    incremental_active: NotRequired[bool]
    include_jobs: NotRequired[bool]
    include_ci_agents: NotRequired[bool]


class SingleWorkflowRunOptions(RepositoryIdentifier):
    run_id: Required[str]
    include_jobs: NotRequired[bool]
    include_ci_agents: NotRequired[bool]


class SingleReleaseOptions(RepositoryIdentifier):
    """Options for fetching a single release."""

    release_id: Required[int]


class ListReleaseOptions(RepositoryIdentifier):
    """Options for listing releases."""

    created_since: NotRequired[datetime | None]


class SingleTagOptions(RepositoryIdentifier):
    """Options for fetching a single tag."""

    tag_name: Required[str]


class ListTagOptions(RepositoryIdentifier):
    """Options for listing tags."""


class SingleBranchOptions(RepositoryIdentifier):
    """Options for fetching a single branch."""

    branch_name: Required[str]
    protection_rules: bool | None


class ListBranchOptions(RepositoryIdentifier):
    """Options for listing branches."""

    protection_rules: Required[bool]
    detailed: Required[bool]
    branch_names: NotRequired[list[str] | None]
    default_branch_only: NotRequired[bool]


class SingleEnvironmentOptions(RepositoryIdentifier):
    """Options for fetching a single environment."""

    name: str
    include_variables: NotRequired[bool]


class ListEnvironmentsOptions(RepositoryIdentifier):
    """Options for listing environments."""

    include_variables: NotRequired[bool]


class SingleDeploymentOptions(RepositoryIdentifier):
    """Options for fetching a single deployment."""

    id: str


class ListDeploymentsOptions(RepositoryIdentifier):
    """Options for listing deployments."""

    task: NotRequired[str | None]
    environment: NotRequired[str | None]
    enrich_with_first_commit: NotRequired[bool]
    created_since: NotRequired[datetime | None]


class SingleDeploymentStatusOptions(RepositoryIdentifier):
    """Options for fetching a single deployment status."""

    deployment_id: Required[str]
    status_id: Required[str]


class ListDeploymentStatusesOptions(RepositoryIdentifier):
    """Options for listing deployment statuses."""

    deployment_id: Required[str]


class SingleDependabotAlertOptions(RepositoryIdentifier):
    """Options for fetching a single Dependabot alert."""

    alert_number: Required[str]


class ListDependabotAlertOptions(SingleOrganizationOptions):
    """Options for listing Dependabot alerts (repo- or org-level)."""

    state: Required[list[str]]
    severity: NotRequired[str | None]
    ecosystem: NotRequired[str | None]
    updated_since: NotRequired[datetime | None]
    repo_name: NotRequired[str | None]
    allowed_repos: NotRequired[list[str] | None]
    exclude_archived: NotRequired[bool]


class SingleCodeScanningAlertOptions(RepositoryIdentifier):
    """Options for fetching a single code scanning alert."""

    alert_number: Required[str]


class ListCodeScanningAlertOptions(SingleOrganizationOptions):
    """Options for listing code scanning alerts (repo- or org-level)."""

    state: Required[str]
    severity: NotRequired[str | None]
    updated_since: NotRequired[datetime | None]
    repo_name: NotRequired[str | None]
    allowed_repos: NotRequired[list[str] | None]
    exclude_archived: NotRequired[bool]


class FileContentOptions(RepositoryIdentifier):
    """Options for fetching file content."""

    file_path: Required[str]
    branch: NotRequired[str | None]


class FileSearchOptions(SingleOrganizationOptions):
    """Options for searching files in repositories."""

    path: Required[str]
    skip_parsing: Required[bool]
    branch: NotRequired[str | None]


class ListFileSearchOptions(SingleOrganizationOptions):
    """Map of repository names to file search options."""

    repo_name: Required[str]
    files: Required[list[FileSearchOptions]]
    changed_since: NotRequired[datetime | None]


class PluginRepositoryOptions(SingleOrganizationOptions):
    """Options for detecting an agent plugin in a single repository."""

    repository: Required[dict[str, Any]]
    branch: Required[str]


class ListPluginOptions(SingleOrganizationOptions):
    """Options for detecting agent plugins across an organization's repositories."""

    repositories: Required[list[PluginRepositoryOptions]]


class SingleFolderOptions(TypedDict):
    repo: str
    path: str


class FolderSearchOptions(SingleOrganizationOptions):
    """Options for searching folders within a repository."""

    path: Required[str]
    branch: NotRequired[str | None]
    repo: Required[dict[str, Any]]


class ListFolderOptions(SingleOrganizationOptions):
    """Grouped folder search options per repository."""

    repo_name: Required[str]
    folders: Required[list[FolderSearchOptions]]
    # Only folders with a change on their branch since then.
    changed_since: NotRequired[datetime | None]


class SingleCollaboratorOptions(RepositoryIdentifier):
    """Options for fetching a single collaborator."""

    username: Required[str]


class ListCollaboratorOptions(RepositoryIdentifier):
    """Options for listing collaborators."""

    affiliation: Required[str]


class BaseSecretScanningAlertOptions(RepositoryIdentifier):
    """Base options for secret scanning alerts."""

    hide_secret: Required[bool]


class SingleSecretScanningAlertOptions(BaseSecretScanningAlertOptions):
    """Options for fetching a single secret scanning alert."""

    alert_number: Required[str]


class ListSecretScanningAlertOptions(SingleOrganizationOptions):
    """Options for listing secret scanning alerts."""

    hide_secret: Required[bool]
    state: Required[str]
    updated_since: NotRequired[datetime | None]
    repo_name: NotRequired[str | None]
    allowed_repos: NotRequired[list[str] | None]
    exclude_archived: NotRequired[bool]


class SinglePackageOptions(SingleOrganizationOptions):
    """Options for fetching a single GitHub package."""

    package_name: Required[str]
    package_type: Required[PackageType]
    org_type: NotRequired[str]
    include_versions: NotRequired[bool]
    max_versions: NotRequired[int | None]


class ListPackageOptions(SingleOrganizationOptions):
    """Options for listing GitHub packages."""

    package_types: Required[Sequence[PackageType]]
    org_type: NotRequired[str]
    visibility: NotRequired[str | None]
    include_versions: NotRequired[bool]
    max_versions: NotRequired[int | None]
