from port_ocean.context.ocean import ocean
from github.actions.cancel_workflow_run_executor import CancelWorkflowRunExecutor
from github.actions.close_issue_executor import CloseIssueExecutor
from github.actions.close_pull_request_executor import ClosePullRequestExecutor
from github.actions.create_issue_executor import CreateIssueExecutor
from github.actions.create_pull_request_executor import CreatePullRequestExecutor
from github.actions.dispatch_workflow_executor import (
    DispatchWorkflowExecutor,
)
from github.actions.edit_issue_executor import EditIssueExecutor
from github.actions.merge_pull_request_executor import MergePullRequestExecutor
from github.actions.review_pull_request_executor import ReviewPullRequestExecutor
from github.actions.update_pull_request_executor import UpdatePullRequestExecutor
from github.actions.external_custom_properties.bulk_delete_external_custom_property_values_executor import (
    BulkDeleteExternalCustomPropertyValuesExecutor,
)
from github.actions.external_custom_properties.bulk_update_external_custom_property_values_executor import (
    BulkUpdateExternalCustomPropertyValuesExecutor,
)
from github.actions.external_custom_properties.update_repo_external_custom_properties_executor import (
    UpdateRepoExternalCustomPropertiesExecutor,
)
from github.actions.create_pr_comment_executor import CreatePrCommentExecutor
from github.actions.edit_pr_comment_executor import EditPrCommentExecutor
from github.actions.delete_pr_comment_executor import DeletePrCommentExecutor
from github.actions.refresh_pull_requests_executor import RefreshPullRequestsExecutor
from github.actions.create_repository_executor import CreateRepositoryExecutor


def register_actions_executors() -> None:
    """Register all actions executors."""
    ocean.register_action_executor(DispatchWorkflowExecutor())
    ocean.register_action_executor(CancelWorkflowRunExecutor())
    ocean.register_action_executor(UpdateRepoExternalCustomPropertiesExecutor())
    ocean.register_action_executor(BulkUpdateExternalCustomPropertyValuesExecutor())
    ocean.register_action_executor(BulkDeleteExternalCustomPropertyValuesExecutor())
    ocean.register_action_executor(CreatePullRequestExecutor())
    ocean.register_action_executor(UpdatePullRequestExecutor())
    ocean.register_action_executor(ClosePullRequestExecutor())
    ocean.register_action_executor(MergePullRequestExecutor())
    ocean.register_action_executor(ReviewPullRequestExecutor())
    ocean.register_action_executor(CreateIssueExecutor())
    ocean.register_action_executor(EditIssueExecutor())
    ocean.register_action_executor(CloseIssueExecutor())
    ocean.register_action_executor(CreatePrCommentExecutor())
    ocean.register_action_executor(EditPrCommentExecutor())
    ocean.register_action_executor(DeletePrCommentExecutor())
    ocean.register_action_executor(RefreshPullRequestsExecutor())
    ocean.register_action_executor(CreateRepositoryExecutor())
