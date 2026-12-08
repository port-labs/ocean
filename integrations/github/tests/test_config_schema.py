from github.core.exporters.skill_exporter.utils import DEFAULT_SKILL_PATHS
from github.core.exporters.mcp_exporter.utils import DEFAULT_MCP_PATHS
from integration import (
    GithubIncludeCommentsSelector,
    GithubMcpSelector,
    GithubPullRequestSelector,
    GithubSkillSelector,
)


def test_skill_path_defaults_omit_unset_repository_filters() -> None:
    defaults = GithubSkillSelector.schema()["properties"]["paths"]["default"]

    assert defaults == [{"path": path} for path in DEFAULT_SKILL_PATHS]


def test_skill_include_skill_folder_defaults_to_false() -> None:
    properties = GithubSkillSelector.schema()["properties"]

    assert properties["includeSkillFolder"]["default"] is False
    assert GithubSkillSelector(query="true").include_skill_folder is False
    assert (
        GithubSkillSelector(query="true", includeSkillFolder=True).include_skill_folder
        is True
    )


def test_mcp_path_defaults_omit_unset_repository_filters() -> None:
    defaults = GithubMcpSelector.schema()["properties"]["paths"]["default"]

    assert defaults == [{"path": path} for path in DEFAULT_MCP_PATHS]


def test_include_comments_defaults_disabled() -> None:
    selector = GithubPullRequestSelector(query="true")
    assert selector.include_comments is None
    assert selector.include_comments_enabled is False
    assert selector.enabled_comment_types() == ()


def test_include_comments_true_enables_all_types() -> None:
    selector = GithubPullRequestSelector.parse_obj(
        {"query": "true", "includeComments": True}
    )
    assert selector.include_comments_enabled is True
    assert selector.enabled_comment_types() == (
        "comment",
        "review",
        "review-summary",
    )


def test_include_comments_object_selects_subset() -> None:
    selector = GithubPullRequestSelector.parse_obj(
        {"query": "true", "includeComments": {"types": ["review"]}}
    )
    assert selector.enabled_comment_types() == ("review",)
    assert selector.includes_comment_type("comment") is False
    assert selector.includes_comment_type("review") is True


def test_include_comments_schema_accepts_object() -> None:
    include_comments = GithubPullRequestSelector.schema()["properties"][
        "includeComments"
    ]
    assert "anyOf" in include_comments or include_comments.get("type") != "boolean"
    from github.helpers.pull_request_comments import ALL_PULL_REQUEST_COMMENT_TYPES

    assert GithubIncludeCommentsSelector().types == list(ALL_PULL_REQUEST_COMMENT_TYPES)
