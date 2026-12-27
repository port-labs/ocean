# GitLab v2 integration knowledge

## Docs

- [Jobs API](https://docs.gitlab.com/api/jobs/)
- [Merge requests API](https://docs.gitlab.com/api/merge_requests/)
- [Merge request approvals API](https://docs.gitlab.com/api/merge_request_approvals/)
- [Merge request reviews](https://docs.gitlab.com/user/project/merge_requests/reviews/)
- [REST API deprecations](https://docs.gitlab.com/api/rest/deprecations/)

## Kind notes

### merge-request

- `enrichWithHeadChecks` builds `__checksSummary` from `head_pipeline` on [Retrieve a merge request](https://docs.gitlab.com/api/merge_requests/#retrieve-a-merge-request). `head_pipeline.id` and `project_id` are integers and `status` is a string. `head_pipeline` has no `name`, and is "Exposed only if the current user can view pipelines for this project".
- For a failing or pending head pipeline, the failing and pending check names come from [List all jobs by pipeline](https://docs.gitlab.com/api/jobs/#list-all-jobs-by-pipeline) and `GET /projects/:id/pipelines/:pipeline_id/bridges`. Job `status` values are listed in [Job status values](https://docs.gitlab.com/api/jobs/#job-status-values).
- The jobs request passes `scope[]` for every status that maps to failure or pending (`BLOCKING_JOB_STATUSES`), so `success` and `skipped` jobs are not paged. `scope` is "an array of job status values", sent as repeated `scope[]=` pairs. `trigger_jobs` documents the same `scope`, but the deprecated `bridges` route does not, so bridges are listed unfiltered; add the same `scope[]` when switching to `trigger_jobs`.
- Live `__checksSummary` updates come from [Pipeline events](https://docs.gitlab.com/user/project/integrations/webhook_events/#pipeline-events). The docs example carries a `merge_request` object (`id`, `iid`, `state`, `source_project_id`, `target_project_id`) but does not say when it is absent, so the integration uses it when present. GitLab can also use a branch pipeline as an MR's `head_pipeline`, so when `merge_request` is missing or null and the pipeline is for a branch (`object_attributes.tag` false) the integration lists the project's open MRs with `source_branch` equal to `object_attributes.ref` ([List project merge requests](https://docs.gitlab.com/api/merge_requests/#list-project-merge-requests)) and refreshes each. Fork MRs that a branch pipeline in the fork feeds are not found this way, because they live in the target project.

- `enrichWithReviewDiscussion` builds `__reviewSummary` from the notes, `GET /projects/:id/merge_requests/:merge_request_iid/approvals` ([Retrieve approval state for a merge request](https://docs.gitlab.com/api/merge_request_approvals/), all tiers) and, only while a request for changes is pending, `GET /projects/:id/merge_requests/:merge_request_iid/versions`.
  - Approvals: "GitLab Community Edition returns only `approved`, `approved_by`, `user_can_approve`, and `user_has_approved`", and there `approved` "is `true` only when at least one approval exists". On Enterprise Edition, licensed or not, `approved` "is `true` when the configured approval rules are satisfied. When no approval rules apply, `approved` is `true` even when `approved_by` is empty." So `approved` with no `approved_by` maps to `none`, and `approved: false` maps to `review_required` only when `approvals_required` is present (Enterprise Edition).
  - Request changes: GA in GitLab 17.3 (flag in 16.11, on by default in 17.2). The docs clear a request only when the requesting reviewer approves, removes it (17.8) or someone bypasses it (19.8). They do not say a push clears it, so the integration compares each pending request with the creation time of the diff version whose `head_commit_sha` is the MR `sha`. Removal and bypass leave no system note that the integration recognizes, so such a request stays pending until the next push or approval.
  - Diff versions: the docs state neither ordering nor pagination, so the integration paginates fully and matches on `head_commit_sha` instead of taking the first item.

## Deprecations to track

- **Pipeline `bridges` route:** deprecated in GitLab 19.2 in favour of `GET /projects/:id/pipelines/:pipeline_id/trigger_jobs`, which was added in the same release ([List all trigger jobs by pipeline](https://docs.gitlab.com/api/jobs/#list-all-trigger-jobs-by-pipeline), [MR 241496](https://gitlab.com/gitlab-org/gitlab/-/merge_requests/241496)). No removal version or date is announced, and REST API v4 does not make breaking removals. `get_pipeline_jobs_and_bridges` still calls `bridges` because `trigger_jobs` does not exist before 19.2. Switch once the oldest supported self-managed GitLab is 19.2 or later, or when GitLab announces a removal.
