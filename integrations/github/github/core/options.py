from datetime import datetime
from collections.abc import Sequence
from typing import Any, List, NotRequired, Optional, Required, TypedDict

from github.helpers.models import RepoSearchParams
from github.helpers.utils import PackageType
from pydantic.v1 import BaseModel, Field


class ListOrganizationOptions(BaseModel):
    organization: Optional[str] = None


class SingleOrganizationOptions(TypedDict):
    organization: Required[str]


class SingleRepositoryOptions(SingleOrganizationOptions):
    name: str
    included_relations: NotRequired[Optional[dict[str, dict[str, Any]]]]


class ListRepositoryOptions(SingleOrganizationOptions):
    """Options for listing repositories."""

    type: str
    organization_type: Required[str]
    search_params: NotRequired[Optional[RepoSearchParams]]
    exclude_archived: NotRequired[bool]
    included_relations: NotRequired[Optional[dict[str, dict[str, Any]]]]
    updated_since: NotRequired[Optional[datetime]]
    pushed_since: NotRequired[Optional[datetime]]


class RepositoryIdentifier(SingleOrganizationOptions):
    """Options for identifying a repository."""

    repo_name: Required[str]
    repo: NotRequired[Optional[dict[str, Any]]]


class SinglePullRequestOptions(RepositoryIdentifier):
    """Options for fetching a single pull request."""

    pr_number: Required[int]
    enrich_with_first_commit: NotRequired[bool]
    exclude_graphql_fields: NotRequired[list[str]]
    include_required_checks_status: NotRequired[bool]
    excluded_required_checks: NotRequired[list[str]]
    include_comments: NotRequired[bool]


class ListPullRequestOptions(RepositoryIdentifier):
    """Options for listing pull requests.

    For closed PRs exactly one cutoff drives filtering: ``updated_after`` filters by
    ``updated_at`` (days lookback); ``closed_after`` filters by ``closed_at`` (closedSinceDate).
    """

    states: Required[list[str]]
    max_results: Required[Optional[int]]
    incremental_cursor: NotRequired[Optional[datetime]]
    updated_after: NotRequired[Optional[datetime]]
    closed_after: NotRequired[Optional[datetime]]
    enrich_with_first_commit: NotRequired[bool]
    exclude_graphql_fields: NotRequired[list[str]]
    include_required_checks_status: NotRequired[bool]
    excluded_required_checks: NotRequired[list[str]]
    include_comments: NotRequired[bool]


class ListPullRequestCommentOptions(RepositoryIdentifier):
    """Options for listing comments on one pull request."""

    pr_number: Required[int]
    pull_request_id: Required[int]


class SinglePullRequestCommentOptions(ListPullRequestCommentOptions):
    """Options for fetching one pull request comment or review."""

    comment_id: Required[int]
    comment_type: Required[str]


class PullRequestGraphQLOptions(BaseModel):
    enrich_with_first_commit: bool = Field(default=False)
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
    labels: NotRequired[Optional[str]]
    updated_since: NotRequired[Optional[datetime]]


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
    max_runs: NotRequired[Optional[int]]
    status: NotRequired[Optional[str]]
    created: NotRequired[Optional[str]]
    incremental_active: NotRequired[bool]


class SingleWorkflowRunOptions(RepositoryIdentifier):
    run_id: Required[str]


class SingleReleaseOptions(RepositoryIdentifier):
    """Options for fetching a single release."""

    release_id: Required[int]


class ListReleaseOptions(RepositoryIdentifier):
    """Options for listing releases."""

    created_since: NotRequired[Optional[datetime]]


class SingleTagOptions(RepositoryIdentifier):
    """Options for fetching a single tag."""

    tag_name: Required[str]


class ListTagOptions(RepositoryIdentifier):
    """Options for listing tags."""


class SingleBranchOptions(RepositoryIdentifier):
    """Options for fetching a single branch."""

    branch_name: Required[str]
    protection_rules: Optional[bool]


class ListBranchOptions(RepositoryIdentifier):
    """Options for listing branches."""

    protection_rules: Required[bool]
    detailed: Required[bool]
    branch_names: NotRequired[Optional[list[str]]]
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

    task: NotRequired[Optional[str]]
    environment: NotRequired[Optional[str]]
    enrich_with_first_commit: NotRequired[bool]
    created_since: NotRequired[Optional[datetime]]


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
    severity: NotRequired[Optional[str]]
    ecosystem: NotRequired[Optional[str]]
    updated_since: NotRequired[Optional[datetime]]
    repo_name: NotRequired[Optional[str]]
    allowed_repos: NotRequired[Optional[list[str]]]
    exclude_archived: NotRequired[bool]


class SingleCodeScanningAlertOptions(RepositoryIdentifier):
    """Options for fetching a single code scanning alert."""

    alert_number: Required[str]


class ListCodeScanningAlertOptions(SingleOrganizationOptions):
    """Options for listing code scanning alerts (repo- or org-level)."""

    state: Required[str]
    severity: NotRequired[Optional[str]]
    updated_since: NotRequired[Optional[datetime]]
    repo_name: NotRequired[Optional[str]]
    allowed_repos: NotRequired[Optional[list[str]]]
    exclude_archived: NotRequired[bool]


class FileContentOptions(RepositoryIdentifier):
    """Options for fetching file content."""

    file_path: Required[str]
    branch: NotRequired[Optional[str]]


class FileSearchOptions(SingleOrganizationOptions):
    """Options for searching files in repositories."""

    path: Required[str]
    skip_parsing: Required[bool]
    branch: NotRequired[Optional[str]]


class ListFileSearchOptions(SingleOrganizationOptions):
    """Map of repository names to file search options."""

    repo_name: Required[str]
    files: Required[List[FileSearchOptions]]
    changed_since: NotRequired[Optional[datetime]]


class PluginRepositoryOptions(SingleOrganizationOptions):
    """Options for detecting an agent plugin in a single repository."""

    repository: Required[dict[str, Any]]
    branch: Required[str]


class ListPluginOptions(SingleOrganizationOptions):
    """Options for detecting agent plugins across an organization's repositories."""

    repositories: Required[List[PluginRepositoryOptions]]


class SingleFolderOptions(TypedDict):
    repo: str
    path: str


class FolderSearchOptions(SingleOrganizationOptions):
    """Options for searching folders within a repository."""

    path: Required[str]
    branch: NotRequired[Optional[str]]
    repo: Required[dict[str, Any]]


class ListFolderOptions(SingleOrganizationOptions):
    """Grouped folder search options per repository."""

    repo_name: Required[str]
    folders: Required[List[FolderSearchOptions]]
    # Only folders with a change on their branch since then.
    changed_since: NotRequired[Optional[datetime]]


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
    updated_since: NotRequired[Optional[datetime]]
    repo_name: NotRequired[Optional[str]]
    allowed_repos: NotRequired[Optional[list[str]]]
    exclude_archived: NotRequired[bool]


class SinglePackageOptions(SingleOrganizationOptions):
    """Options for fetching a single GitHub package."""

    package_name: Required[str]
    package_type: Required[PackageType]
    org_type: NotRequired[str]
    include_versions: NotRequired[bool]
    max_versions: NotRequired[Optional[int]]


class ListPackageOptions(SingleOrganizationOptions):
    """Options for listing GitHub packages."""

    package_types: Required[Sequence[PackageType]]
    org_type: NotRequired[str]
    visibility: NotRequired[Optional[str]]
    include_versions: NotRequired[bool]
    max_versions: NotRequired[Optional[int]]
