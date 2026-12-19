import json
from collections.abc import Iterable, Mapping

from github.core.options import PullRequestGraphQLOptions

PAGE_INFO_FRAGMENT = """
fragment PageInfoFields on PageInfo {
  hasNextPage
  endCursor
}
"""


LIST_ORG_MEMBER_GQL = f"""
{PAGE_INFO_FRAGMENT}
query OrgMemberQuery(
  $organization: String!
  $first: Int = 25
  $after: String
) {{
    organization(login: $organization) {{
      membersWithRole(
        first: $first
        after: $after
      ) {{
        nodes {{
            ... on User {{
              login
              id
              databaseId
              email
              name
            }}
        }}
        pageInfo {{
        ...PageInfoFields
        }}
      }}
    }}
}}
"""

LIST_ORG_MEMBER_WITH_VERIFIED_EMAILS_GQL = f"""
{PAGE_INFO_FRAGMENT}
query OrgMemberQuery(
  $organization: String!
  $first: Int = 25
  $after: String
) {{
    organization(login: $organization) {{
      membersWithRole(
        first: $first
        after: $after
      ) {{
        nodes {{
            ... on User {{
              login
              id
              databaseId
              email
              name
              organizationVerifiedDomainEmails(login: $organization)
            }}
        }}
        pageInfo {{
        ...PageInfoFields
        }}
      }}
    }}
}}
"""

FETCH_GITHUB_USER_GQL = """
        query ($login: String!) {
            user(login: $login) {
                login
                email
                name
            }
        }
        """

FETCH_GITHUB_USER_WITH_VERIFIED_EMAILS_GQL = """
        query ($login: String!, $organization: String!) {
            user(login: $login) {
                login
                email
                name
                organizationVerifiedDomainEmails(login: $organization)
            }
        }
        """

TEAM_FIELDS_FRAGMENT = """
fragment TeamFields on Team {
  slug
  id
  databaseId
  name
  description
  privacy
  notificationSetting
  url
}
"""

LIST_TEAM_MEMBERS_GQL = f"""
{PAGE_INFO_FRAGMENT}
{TEAM_FIELDS_FRAGMENT}
query getTeamMembers(
  $organization: String!,
  $first: Int = 25,         # For team pagination (default handled by GraphQL client if not overridden)
  $after: String,           # For team pagination
  $memberFirst: Int = 50,   # For member pagination (matches exporter's default)
  $memberAfter: String      # For member pagination
) {{
  organization(login: $organization){{
    teams(first: $first, after: $after){{ # Team pagination
      nodes{{
        ...TeamFields

        members(first: $memberFirst, after: $memberAfter){{
          nodes{{
            login
            name
            email
            isSiteAdmin
          }}

          pageInfo{{
            ...PageInfoFields
          }}
        }}
      }}
      pageInfo{{
        ...PageInfoFields
      }}
  }}
}}
}}
"""

TEAM_MEMBER_FRAGMENT = """
fragment TeamMemberFields on Team {
  members(first: $memberFirst, after: $memberAfter) {
    nodes {
      id
      login
      name
      isSiteAdmin
      email
    }
    pageInfo {
      ...PageInfoFields
    }
  }
}
"""


FETCH_TEAM_WITH_MEMBERS_GQL = f"""
{PAGE_INFO_FRAGMENT}
{TEAM_FIELDS_FRAGMENT}
{TEAM_MEMBER_FRAGMENT}

query getTeam(
  $organization: String!,
  $slug: String!,
  $memberFirst: Int = 25,
  $memberAfter: String
) {{
  organization(login: $organization) {{
    team(slug: $slug) {{
      ...TeamFields
      ...TeamMemberFields
    }}
  }}
}}
"""


LIST_EXTERNAL_IDENTITIES_GQL = f"""
    {PAGE_INFO_FRAGMENT}
    query ($organization: String!, $first: Int = 25, $after: String) {{
      organization(login: $organization) {{
        samlIdentityProvider {{
          ssoUrl
          externalIdentities(first: $first, after: $after) {{
            edges {{
              node {{
                guid
                samlIdentity {{
                  nameId
                  emails {{
                    primary
                    type
                    value
                  }}
                }}
                user {{
                  login
                }}
              }}
            }}
            pageInfo {{
            ...PageInfoFields
            }}
          }}
        }}
      }}
    }}
"""

VIEWER_ENTERPRISE_GQL = """
    query {
      viewer {
        enterprises(first: 1) {
          nodes {
            slug
          }
        }
      }
    }
"""

LIST_ENTERPRISE_EXTERNAL_IDENTITIES_GQL = f"""
    {PAGE_INFO_FRAGMENT}
    query ($enterprise: String!, $first: Int = 25, $after: String) {{
      enterprise(slug: $enterprise) {{
        ownerInfo {{
          samlIdentityProvider {{
            externalIdentities(first: $first, after: $after) {{
              edges {{
                node {{
                  guid
                  samlIdentity {{
                    nameId
                    emails {{
                      primary
                      type
                      value
                    }}
                  }}
                  user {{
                    login
                  }}
                }}
              }}
              pageInfo {{
              ...PageInfoFields
              }}
            }}
          }}
        }}
      }}
    }}
"""

PR_COMMITS_TOTAL_ONLY = """
commits { totalCount }
"""

PR_COMMITS_WITH_FIRST = """
commits(first: 1) {
    totalCount
    nodes {
      commit {
        oid
        committedDate
      }
    }
  }
"""


PR_DRAFT_FIELD_NAME = "isDraft"


def _pr_optional_field_defs(
    options: PullRequestGraphQLOptions,
) -> list[tuple[str, str]]:
    return [
        ("state", "state"),
        ("locked", "locked"),
        ("body", "body"),
        ("createdAt", "createdAt"),
        ("updatedAt", "updatedAt"),
        ("closedAt", "closedAt"),
        ("mergedAt", "mergedAt"),
        (PR_DRAFT_FIELD_NAME, PR_DRAFT_FIELD_NAME),
        ("headRefName", "headRefName"),
        ("baseRefName", "baseRefName"),
        ("mergeable", "mergeable"),
        ("mergeStateStatus", "mergeStateStatus"),
        ("reviewDecision", "reviewDecision"),
        ("authorAssociation", "authorAssociation"),
        ("activeLockReason", "activeLockReason"),
        ("merged", "merged"),
        ("permalink", "permalink"),
        ("canBeRebased", "canBeRebased"),
        ("closed", "closed"),
        ("maintainerCanModify", "maintainerCanModify"),
        ("lastEditedAt", "lastEditedAt"),
        ("additions", "additions"),
        ("deletions", "deletions"),
        ("changedFiles", "changedFiles"),
        ("headRefOid", "headRefOid"),
        (
            "headRef",
            """headRef {
        name
        target {
          ... on Commit {
            oid
          }
        }
      }""",
        ),
        (
            "baseRef",
            """baseRef {
        name
        target {
          ... on Commit {
            oid
          }
        }
      }""",
        ),
        (
            "author",
            """author {
        login
        avatarUrl
        url
        __typename
      }""",
        ),
        (
            "mergedBy",
            """mergedBy {
        login
        avatarUrl
        url
        __typename
      }""",
        ),
        ("mergeCommit", "mergeCommit { oid }"),
        ("potentialMergeCommit", "potentialMergeCommit { oid }"),
        (
            "assignees",
            """assignees(first: 10) {
        nodes {
          login
          avatarUrl
          url
          __typename
        }
      }""",
        ),
        (
            "reviewRequests",
            """reviewRequests(first: 10) {
        nodes {
          requestedReviewer {
            __typename
            ... on User {
              login
              avatarUrl
              url
              __typename
            }
            ... on Team {
              name
              slug
            }
          }
        }
      }""",
        ),
        (
            "labels",
            """labels(first: 10) {
        nodes {
          id
          url
          name
          color
          isDefault
          description
        }
      }""",
        ),
        (
            "milestone",
            """milestone {
        number
        title
        description
        dueOn
        url
      }""",
        ),
        ("comments", "comments { totalCount }"),
        ("reviewThreads", "reviewThreads { totalCount }"),
        (
            "reviews",
            """
            reviews (last: 10) {
              nodes {
                state
                body
                createdAt
                submittedAt
                commit {
                  oid
                }
                author {
                  login
                  avatarUrl
                  url
                  __typename

                }

              }
            }
        """,
        ),
        ("statusCheckRollup", "statusCheckRollup { state }"),
        (
            "commits",
            (
                PR_COMMITS_WITH_FIRST
                if options.enrich_with_first_commit
                else PR_COMMITS_TOTAL_ONLY
            ),
        ),
        (
            "autoMergeRequest",
            """autoMergeRequest {
        enabledAt
        mergeMethod
        commitHeadline
        commitBody
      }""",
        ),
    ]


ALL_OPTIONAL_PR_FIELD_NAMES = [
    name for name, _ in _pr_optional_field_defs(PullRequestGraphQLOptions())
]

_PR_RELATION_FIELDS = [
    "reviewRequests",
    "reviews",
    "reviewThreads",
    "assignees",
    "statusCheckRollup",
    "labels",
]
_PR_COMMIT_FIELDS = [
    "commits",
    "mergeCommit",
    "potentialMergeCommit",
    "headRef",
    "baseRef",
    "headRefOid",
    "additions",
    "deletions",
    "changedFiles",
]

# Ordered tiers of PullRequest fields to shed when a query keeps exceeding
# GitHub's GraphQL execution budget. Stripping is gradual: each successive retry
# drops the next tier *in addition to* every earlier one, cheapest-to-lose first,
# so we only give up the more valuable fields once the lighter ones haven't
# helped. The final tier is everything else, leaving only the required fields.
EXPENSIVE_PR_GRAPHQL_FIELD_TIERS: list[list[str]] = [
    _PR_RELATION_FIELDS,
    _PR_COMMIT_FIELDS,
    [
        name
        for name in ALL_OPTIONAL_PR_FIELD_NAMES
        if name not in {*_PR_RELATION_FIELDS, *_PR_COMMIT_FIELDS}
    ],
]


def resolve_excluded_pr_fields(
    options: PullRequestGraphQLOptions,
    extra_excluded_fields: Iterable[str] | None = None,
) -> set[str]:
    user_excluded = set(options.exclude_graphql_fields)
    if options.include_required_checks_status:
        user_excluded.discard(PR_DRAFT_FIELD_NAME)
    if not options.include_review_and_check_status:
        user_excluded.update({"reviewDecision", "statusCheckRollup"})
    return user_excluded | set(extra_excluded_fields or [])


def generate_pr_fields(
    options: PullRequestGraphQLOptions,
    extra_excluded_fields: Iterable[str] | None = None,
    include_required_fields: bool = True,
) -> str:
    required_fields = [
        "url",
        "id",
        "fullDatabaseId",
        "number",
        "title",
    ]

    optional_fields = _pr_optional_field_defs(options)

    excluded = resolve_excluded_pr_fields(options, extra_excluded_fields)
    filtered_optional_fields = [
        body for name, body in optional_fields if name not in excluded
    ]

    return "\n".join(
        [
            *(required_fields if include_required_fields else []),
            *filtered_optional_fields,
        ]
    )


def generate_list_pull_requests_gql(
    options: PullRequestGraphQLOptions,
    order_by_field: str = "CREATED_AT",
    extra_excluded_fields: Iterable[str] | None = None,
) -> str:
    return f"""
{PAGE_INFO_FRAGMENT}
query ListPullRequests(
  $organization: String!,
  $repo: String!,
  $states: [PullRequestState!],
  $first: Int = 25,
  $after: String
) {{
  repository(owner: $organization, name: $repo) {{
    pullRequests(
      first: $first,
      after: $after,
      states: $states,
      orderBy: {{ field: {order_by_field}, direction: DESC }}
    ) {{
      nodes {{
{generate_pr_fields(options, extra_excluded_fields)}
      }}
      pageInfo {{
        ...PageInfoFields
      }}
    }}
  }}
}}
"""


def generate_pull_request_details_gql(
    options: PullRequestGraphQLOptions,
    extra_excluded_fields: Iterable[str] | None = None,
    include_required_fields: bool = True,
) -> str:
    return f"""
query PullRequestDetails(
  $organization: String!,
  $repo: String!,
  $prNumber: Int!
) {{
  repository(owner: $organization, name: $repo) {{
    pullRequest(number: $prNumber) {{
{generate_pr_fields(options, extra_excluded_fields, include_required_fields)}
    }}
  }}
}}
"""


REQUIRED_CHECKS_CONTEXTS_PAGE_SIZE = 100


def _pr_required_checks_selection(pr_number: int, after: str | None) -> str:
    # isRequired takes the PR as an inline argument, so the selection cannot be a
    # shared fragment.
    after_argument = f", after: {json.dumps(after)}" if after else ""
    return f"""
      number
      state
      headRefOid
      baseRef {{
        refUpdateRule {{
          requiredStatusCheckContexts
        }}
      }}
      commits(last: 1) {{
        nodes {{
          commit {{
            oid
            statusCheckRollup {{
              contexts(first: $first{after_argument}) {{
                pageInfo {{
                  hasNextPage
                  endCursor
                }}
                nodes {{
                  __typename
                  ... on CheckRun {{
                    name
                    status
                    conclusion
                    startedAt
                    completedAt
                    isRequired(pullRequestNumber: {pr_number})
                  }}
                  ... on StatusContext {{
                    context
                    state
                    createdAt
                    isRequired(pullRequestNumber: {pr_number})
                  }}
                }}
              }}
            }}
          }}
        }}
      }}"""


def required_checks_alias(pr_number: int) -> str:
    return f"pr_{pr_number}"


_GRAPHQL_COMMENT_AUTHOR = """
          author {
            login
            avatarUrl
            url
            __typename
          }"""


def _pr_comments_selection(
    *,
    include_issue_comments: bool,
    include_reviews: bool,
    include_review_comments: bool,
) -> str:
    lines = ["      number"]
    if include_issue_comments:
        lines.append(f"""      comments(last: $commentLimit) {{
        nodes {{
          databaseId
          body
          createdAt
          updatedAt
          url
{_GRAPHQL_COMMENT_AUTHOR}
        }}
      }}""")
    if include_reviews:
        lines.append(f"""      reviews(last: $commentLimit) {{
        nodes {{
          databaseId
          body
          submittedAt
          url
          state
{_GRAPHQL_COMMENT_AUTHOR}
        }}
      }}""")
    if include_review_comments:
        lines.append(f"""      reviewThreads(last: $commentLimit) {{
        nodes {{
          comments(last: $commentLimit) {{
            nodes {{
              databaseId
              body
              createdAt
              updatedAt
              url
              path
{_GRAPHQL_COMMENT_AUTHOR}
            }}
          }}
        }}
      }}""")
    return "\n".join(lines)


def generate_pull_requests_review_and_checks_gql(pr_numbers: Iterable[int]) -> str:
    """Aliased pullRequest selections for reviewDecision and statusCheckRollup only."""
    selections = "\n".join(
        f"""    {required_checks_alias(number)}: pullRequest(number: {number}) {{
      reviewDecision
      statusCheckRollup {{ state }}
    }}""" for number in pr_numbers
    )
    return f"""
query PullRequestsReviewAndChecks(
  $organization: String!,
  $repo: String!
) {{
  repository(owner: $organization, name: $repo) {{
{selections}
  }}
}}
"""


def generate_pull_requests_comments_gql(
    pr_numbers: Iterable[int],
    comment_types: Iterable[str],
) -> str:
    """Aliased pullRequest selections for the last-N comment streams per PR."""
    types = set(comment_types)
    include_issue = "comment" in types
    include_reviews = "review-summary" in types
    include_inline = "review" in types
    selections = "\n".join(
        f"""    {required_checks_alias(number)}: pullRequest(number: {number}) {{
{_pr_comments_selection(
    include_issue_comments=include_issue,
    include_reviews=include_reviews,
    include_review_comments=include_inline,
)}
    }}""" for number in pr_numbers
    )
    return f"""
query PullRequestsComments(
  $organization: String!,
  $repo: String!,
  $commentLimit: Int!
) {{
  repository(owner: $organization, name: $repo) {{
{selections}
  }}
}}
"""


PULL_REQUEST_COMMITS_PAGE_SIZE = 100

_COMMIT_USER_FIELDS = """                login
                databaseId
                id
                avatarUrl
                url"""


def _pr_commits_selection(after: str | None) -> str:
    after_argument = f", after: {json.dumps(after)}" if after else ""
    return f"""
      number
      commits(first: $first{after_argument}) {{
        pageInfo {{
          hasNextPage
          endCursor
        }}
        nodes {{
          commit {{
            id
            oid
            url
            message
            tree {{
              oid
            }}
            signature {{
              isValid
              state
            }}
            author {{
              name
              email
              date
              user {{
{_COMMIT_USER_FIELDS}
              }}
            }}
            committer {{
              name
              email
              date
              user {{
{_COMMIT_USER_FIELDS}
              }}
            }}
            parents(first: 2) {{
              nodes {{
                oid
              }}
            }}
          }}
        }}
      }}"""


def generate_pull_requests_commits_gql(
    cursors_by_pr_number: Mapping[int, str | None],
) -> str:
    """One aliased pullRequest selection per PR, each reading a page of its commits.

    ``cursors_by_pr_number`` maps a PR number to the commits cursor to continue from
    (``None`` for the first page). The page size is the ``$first`` variable.
    """
    selections = "\n".join(
        f"""    {required_checks_alias(number)}: pullRequest(number: {number}) {{
{_pr_commits_selection(after)}
    }}""" for number, after in cursors_by_pr_number.items()
    )
    return f"""
query PullRequestsCommits(
  $organization: String!,
  $repo: String!,
  $first: Int!
) {{
  repository(owner: $organization, name: $repo) {{
{selections}
  }}
}}
"""


def generate_pull_requests_required_checks_gql(
    cursors_by_pr_number: Mapping[int, str | None],
) -> str:
    """One aliased pullRequest selection per PR, each reading a page of its check contexts.

    ``cursors_by_pr_number`` maps a PR number to the contexts cursor to continue from
    (``None`` for the first page). The page size is the ``$first`` variable, so the
    retry transport can step it down when GitHub times the query out.
    """
    selections = "\n".join(
        f"""    {required_checks_alias(number)}: pullRequest(number: {number}) {{
{_pr_required_checks_selection(number, after)}
    }}""" for number, after in cursors_by_pr_number.items()
    )
    return f"""
query PullRequestsRequiredChecks(
  $organization: String!,
  $repo: String!,
  $first: Int!
) {{
  repository(owner: $organization, name: $repo) {{
{selections}
  }}
}}
"""


REPOSITORY_FRAGMENT = """
fragment RepositoryFields on Repository {
  id
  name
  nameWithOwner
  description
  url
  homepageUrl
  isPrivate
  createdAt
  updatedAt
  pushedAt
  defaultBranchRef { name }
  primaryLanguage { name }
  visibility
}
"""


TEAM_REPOSITORY_FRAGMENT = """
fragment TeamRepositoryFields on Team {
  repositories(first: $repoFirst, after: $repoAfter) {
    nodes {
      ...RepositoryFields
    }
    pageInfo {
      ...PageInfoFields
    }
  }
}
"""

SINGLE_TEAM_WITH_MEMBERS_AND_REPOS_GQL = f"""
{PAGE_INFO_FRAGMENT}
{TEAM_FIELDS_FRAGMENT}
{TEAM_MEMBER_FRAGMENT}
{REPOSITORY_FRAGMENT}
{TEAM_REPOSITORY_FRAGMENT}

query getTeamWithMembersAndRepos(
  $organization: String!,
  $slug: String!,
  $memberFirst: Int = 50,
  $memberAfter: String,
  $repoFirst: Int = 25,
  $repoAfter: String
) {{
  organization(login: $organization) {{
    team(slug: $slug) {{
      ...TeamFields
      ...TeamMemberFields
      ...TeamRepositoryFields
    }}
  }}
}}
"""
