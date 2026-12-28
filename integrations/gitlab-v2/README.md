# gitlab-v2

An integration used to import gitlab-v2 resources into Port.

#### Install & use the integration - [Integration documentation](https://docs.getport.io/build-your-software-catalog/sync-data-to-catalog/) *Replace this link with a link to this integration's documentation*

#### Develop & improve the integration - [Ocean integration development documentation](https://ocean.getport.io/develop-an-integration/)

## Merge request comments

`enrichWithReviewDiscussion` defaults to false and is not part of the default mapping. When enabled on a `merge-request` block, the integration fetches notes once and attaches raw `__notes` plus normalized `__comments` for `itemsToParse`. Add another `merge-request` block for merge requests that should carry comments, and leave the default block unchanged.

`__notes` is the full note list from GitLab. `__comments` omits activity system notes (for example `added 1 commit` or `changed the description`); those stay on `__notes` only. Review-state system notes (approval, unapproval, requested changes, submitted review) still appear under `__comments`.

The same flag attaches `__reviewSummary` to each merge request: `review_status` (`approved`, `changes_requested`, `review_required`, `none` or `unknown`) relative to the head commit, and `last_changes_requested_at`. A request for changes counts until its reviewer approves; a push after it makes the status `review_required`. Otherwise the approval state decides: `approved` once the approval rules are satisfied and someone approved, `review_required` while rules are unmet, and `none` when no rules apply and nobody approved. `unknown` means the notes could not be fetched.

Limit that block with `states` and `updatedAfter`. The integration applies both before it calls the notes API.

```yaml
- kind: merge-request
  selector:
    query: 'true'
    states:
      - opened
    updatedAfter: 14
    enrichWithReviewDiscussion: true
  port:
    itemsToParse: .__comments
    entity:
      mappings:
        identifier: .item.__commentId
        title: .item.body // "" | .[0:120]
        blueprint: '"gitlabMergeRequestComment"'
        properties:
          body: .item.body
          author: .item.author.username // .item.author.name
          createdAt: .item.created_at
          updatedAt: .item.updated_at // .item.created_at
          url: .item.url
          commentType: .item.__commentType
          authorRole: .item.__authorRole
          reviewState: .item.__reviewState // null
          path: .item.path // null
          commitSha: .item.commit_sha // null
        relations:
          mergeRequest: .id | tostring
```

Note items keep GitLab's raw fields. `__commentId` is `{mergeRequestId}/{noteId}`. `__commentType` is `review_comment` for inline diff notes (`DiffNote`, `LegacyDiffNote`, or any note with a `position`), `review` for system approval, unapproval, change-request, or review-submitted notes, and `comment` otherwise. System review notes set `__reviewState` when the body matches GitLab's fixed strings (`approved`, `unapproved`, `changes_requested`, `commented`). `__authorRole` is `human`, `bot`, `agent`, or `unknown` (`codingAgentUsernames` marks agents). Inline diff notes may include `path` and `commit_sha`.

## Merge request commits

`enrichWithCommits` defaults to false. When enabled, commits are attached under `__commits` in the shape expected by software factory `_pull_request` (`sha`, `authored_at`, `author_name`, `author_email`, `author_login`, `author_role`, `co_author_emails`, `is_merge`). Set `codingAgentUsernames` on the selector so agent-authored commits get `author_role: agent`. Co-authors are taken from GitLab `extended_trailers` / `trailers` when present, otherwise from `Co-authored-by:` lines in `message`. `is_merge` is true when GitLab returns more than one `parent_id`; some older GitLab versions omit `parent_ids`, so merge commits may appear as non-merge until the instance returns them.
