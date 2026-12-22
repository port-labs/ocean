from github.core.options import PullRequestGraphQLOptions
from github.helpers.gql_queries import (
    ALL_OPTIONAL_PR_FIELD_NAMES,
    generate_list_pull_requests_gql,
    generate_pr_fields,
    generate_pull_request_details_gql,
    generate_pull_requests_comments_gql,
)
from github.helpers.pull_request_comments import ALL_PULL_REQUEST_COMMENT_TYPES


class TestGeneratePullRequestDetailsGql:
    def test_does_not_include_page_info_fragment(self) -> None:
        options = PullRequestGraphQLOptions()
        query = generate_pull_request_details_gql(options)
        assert "PageInfoFields" not in query

    def test_list_query_includes_page_info_fragment(self) -> None:
        options = PullRequestGraphQLOptions()
        query = generate_list_pull_requests_gql(options)
        assert "PageInfoFields" in query

    def test_includes_required_fields_by_default(self) -> None:
        query = generate_pull_request_details_gql(PullRequestGraphQLOptions())
        assert "fullDatabaseId" in query

    def test_reviews_fetch_the_latest_with_commit_and_submitted_at(self) -> None:
        query = generate_pull_request_details_gql(PullRequestGraphQLOptions())
        # `first: N` would return the oldest N reviews and hide recent ones on busy PRs.
        assert "reviews (last: 10)" in query
        assert "reviews (first:" not in query
        assert "submittedAt" in query
        assert "commit {" in query

    def test_can_omit_required_fields_for_single_field_fetch(self) -> None:
        # A backfill query for just `additions` selects that field and nothing else.
        options = PullRequestGraphQLOptions()
        fields = generate_pr_fields(
            options,
            extra_excluded_fields=[
                f for f in ALL_OPTIONAL_PR_FIELD_NAMES if f != "additions"
            ],
            include_required_fields=False,
        )
        assert fields.strip() == "additions"

    def test_pr_query_includes_change_metrics_by_default(self) -> None:
        options = PullRequestGraphQLOptions()
        query = generate_pull_request_details_gql(options)
        assert "additions" in query
        assert "deletions" in query
        assert "changedFiles" in query

    def test_can_exclude_change_metrics_fields(self) -> None:
        options = PullRequestGraphQLOptions(
            exclude_graphql_fields=["additions", "deletions", "changedFiles"]
        )
        query = generate_pull_request_details_gql(options)
        assert "additions" not in query
        assert "deletions" not in query
        assert "changedFiles" not in query

    def test_can_exclude_block_fields(self) -> None:
        options = PullRequestGraphQLOptions(
            exclude_graphql_fields=["author", "headRef"]
        )
        query = generate_pull_request_details_gql(options)
        # The top-level `author` block is excluded; the only remaining
        # `author {` is the one nested under the `reviews` block.
        assert query.count("author {") == 1
        assert "headRef {" not in query


class TestRequiredChecksKeepsTheDraftField:
    def test_user_exclusion_of_is_draft_is_ignored_with_required_checks(self) -> None:
        options = PullRequestGraphQLOptions(
            exclude_graphql_fields=["isDraft", "body"],
            include_required_checks_status=True,
        )
        fields = generate_pr_fields(options)
        assert "isDraft" in fields.split("\n")
        assert "body" not in fields.split("\n")

    def test_user_exclusion_of_is_draft_applies_without_required_checks(self) -> None:
        options = PullRequestGraphQLOptions(exclude_graphql_fields=["isDraft"])
        assert "isDraft" not in generate_pr_fields(options).split("\n")

    def test_fallback_tiers_can_still_shed_is_draft(self) -> None:
        options = PullRequestGraphQLOptions(include_required_checks_status=True)
        fields = generate_pr_fields(options, extra_excluded_fields=["isDraft"])
        assert "isDraft" not in fields.split("\n")


class TestGeneratePullRequestsCommentsGql:
    def test_includes_selected_comment_streams_and_limit_variable(self) -> None:
        query = generate_pull_requests_comments_gql(
            [3, 9], ALL_PULL_REQUEST_COMMENT_TYPES
        )
        assert "$commentLimit: Int!" in query
        assert "comments(last: $commentLimit)" in query
        assert "reviews(last: $commentLimit)" in query
        assert "reviewThreads(last: $commentLimit)" in query
        assert "pr_3: pullRequest(number: 3)" in query
        assert "pr_9: pullRequest(number: 9)" in query

    def test_omits_unselected_streams(self) -> None:
        query = generate_pull_requests_comments_gql([1], ["comment"])
        assert "comments(last: $commentLimit)" in query
        assert "reviews(last:" not in query
        assert "reviewThreads(last:" not in query
