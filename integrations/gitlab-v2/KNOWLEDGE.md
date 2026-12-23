# GitLab v2 integration knowledge

## Docs

- [Jobs API](https://docs.gitlab.com/api/jobs/)
- [Merge requests API](https://docs.gitlab.com/api/merge_requests/)
- [REST API deprecations](https://docs.gitlab.com/api/rest/deprecations/)

## Kind notes

### merge-request

- `enrichWithHeadChecks` builds `__checksSummary` from `head_pipeline` on [Retrieve a merge request](https://docs.gitlab.com/api/merge_requests/#retrieve-a-merge-request). `head_pipeline.id` and `project_id` are integers and `status` is a string. `head_pipeline` has no `name`, and is "Exposed only if the current user can view pipelines for this project".
- For a failing or pending head pipeline, the failing and pending check names come from [List all jobs by pipeline](https://docs.gitlab.com/api/jobs/#list-all-jobs-by-pipeline) and `GET /projects/:id/pipelines/:pipeline_id/bridges`. Job `status` values are listed in [Job status values](https://docs.gitlab.com/api/jobs/#job-status-values).
- The jobs request passes `scope[]` for every status that maps to failure or pending (`BLOCKING_JOB_STATUSES`), so `success` and `skipped` jobs are not paged. `scope` is "an array of job status values", sent as repeated `scope[]=` pairs. `trigger_jobs` documents the same `scope`, but the deprecated `bridges` route does not, so bridges are listed unfiltered; add the same `scope[]` when switching to `trigger_jobs`.

## Deprecations to track

- **Pipeline `bridges` route:** deprecated in GitLab 19.2 in favour of `GET /projects/:id/pipelines/:pipeline_id/trigger_jobs`, which was added in the same release ([List all trigger jobs by pipeline](https://docs.gitlab.com/api/jobs/#list-all-trigger-jobs-by-pipeline), [MR 241496](https://gitlab.com/gitlab-org/gitlab/-/merge_requests/241496)). No removal version or date is announced, and REST API v4 does not make breaking removals. `get_pipeline_jobs_and_bridges` still calls `bridges` because `trigger_jobs` does not exist before 19.2. Switch once the oldest supported self-managed GitLab is 19.2 or later, or when GitLab announces a removal.
