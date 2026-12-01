# github

An integration used to import github resources into Port.

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/) *Replace this link with a link to this integration's documentation*

#### Develop & improve the integration - [Ocean integration development documentation](https://ocean.getport.io/develop-an-integration/)

## Pull request comments

`includeComments` defaults to false and is not part of the default mapping. Add another `pull-request` block for the pull requests that should carry comments, and leave the default block unchanged.

Limit that block with `repoSearch` and `states`. The integration applies both before it calls the comments API.

```yaml
- kind: pull-request
  selector:
    query: 'true'
    repoSearch:
      query: 'org:my-org topic:needs-review'
    states:
      - open
    includeComments: true
  port:
    itemsToParse: .__comments
    entity:
      mappings:
        identifier: .item.__commentId
        title: .item.body // "" | .[0:120]
        blueprint: '"githubPullRequestComment"'
        properties:
          body: .item.body
          author: .item.user.login
          createdAt: .item.created_at // .item.submitted_at
          updatedAt: .item.updated_at // .item.submitted_at
          url: .item.html_url // .item.url
          commentType: .item.__commentType
        relations:
          pullRequest: .head.repo.name + (.id|tostring)
```

Comment items keep GitHub's raw fields. `__commentId` is `{repo}/{prNumber}/{commentType}/{id}`. `__commentType` is `comment`, `review`, or `review-summary`.

## Pull request commits

`includeCommits` defaults to false. When it is true, each pull request gets `__commits`: the raw items from GitHub's [list commits on a pull request](https://docs.github.com/en/rest/pulls/pulls#list-commits-on-a-pull-request) endpoint, oldest first. GitHub returns at most 250 commits per pull request. Each pull request costs one extra API call per 100 commits, on resync and on every pull request and comment webhook. Narrow the block with `repoSearch` and `states` the same way as for comments.

Commits stay on the pull request entity, so no `itemsToParse` is needed. For example, to fill an array property:

```yaml
- kind: pull-request
  selector:
    query: 'true'
    includeCommits: true
  port:
    entity:
      mappings:
        identifier: .head.repo.name + (.id|tostring)
        blueprint: '"githubPullRequest"'
        properties:
          commits: >-
            .__commits // null | if . == null then null else map({
              sha: .sha,
              authored_at: .commit.author.date,
              author_name: .commit.author.name,
              author_email: .commit.author.email,
              author_login: .author.login,
              author_role: (if .author == null then "unknown"
                elif (.author.login | IN("cursoragent", "claude", "devin-ai-integration[bot]")) then "agent"
                elif .author.type == "Bot" then "bot" else "human" end),
              co_author_emails: [.commit.message | scan("(?im)^co-authored-by:.*<([^>]+)>") | .[0]],
              is_merge: ((.parents | length) > 1)
            }) end
```

`author` is the GitHub account linked to the commit email, or null when none matches. Adjust the agent login list to the accounts your agents commit as.