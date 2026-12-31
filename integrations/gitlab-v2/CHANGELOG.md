# Changelog - Ocean - gitlab-v2

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.29.1 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.29.0 (2026-12-31)


### Improvements

- Aligned the default blueprints and mapping with the defaults Port creates when it sets up the integration, so new installations start with the same data model. Projects now map to a gitlabRepository blueprint instead of service


## 0.28.2 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.28.1 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.28.0 (2026-12-29)


### Features

- Added a merge_merge_request action that merges a GitLab merge request, with optional squash, custom commit messages, source branch removal, and an expected head SHA guard


## 0.27.6 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.27.5 (2026-12-28)


### Improvements

- Add test coverage for asking the user to sign in again when GitLab rejects their token


## 0.27.4 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.27.3 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.27.2 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.27.1 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.27.0 (2026-12-24)


### Features

- Added test connection (probe) support, verifying the GitLab token and the read access of each resource kind in each group the token belongs to


## 0.26.2 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.26.1 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.26.0 (2026-12-24)


### Features

- >-
    Pipeline webhook events now refresh the related merge-request entities when
    enrichWithHeadChecks is enabled, so __checksSummary (checks_status,
    required_checks_failing and required_checks_pending) stays current as
    pipelines progress. Only open merge requests are refreshed: merge request
    pipelines refresh the merge request in the event, and branch pipelines
    refresh the open merge requests of that branch with one extra list call per
    event


## 0.25.0 (2026-12-23)


### Features

- >-
    Attach __reviewSummary to merge requests when enrichWithReviewDiscussion is
    enabled, with review_status (approved, changes_requested, review_required, none
    or unknown) relative to the head commit and last_changes_requested_at, for the
    software factory _pull_request. Adds one approvals call per merge request, and
    lists diff versions only while a request for changes is pending. Normalized
    __comments now report created_at as ISO 8601 with a +00:00 offset (for
    example 2026-10-01T00:00:00+00:00) instead of GitLab's Z suffix


## 0.24.1 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.24.0 (2026-12-23)


### Improvements

- >-
    Merge request __checksSummary now lists the names of the failing and pending
    required jobs and bridges of the head pipeline (jobs with allow_failure are
    skipped) instead of the pipeline name when enrichWithHeadChecks is enabled.
    required_checks_failing and required_checks_pending are null when the jobs of a
    non-successful pipeline were not read (enrichWithHeadChecks off, or the request
    failed); use `// []` in mapping JQ where an array is expected. A merge request
    without a head pipeline now gets a __checksSummary object with checks_status
    "none" and empty lists, instead of a null __checksSummary; mappings that check
    `.__checksSummary == null` should check `.__checksSummary.checks_status == "none"`
    instead


## 0.23.2 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.23.1 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.23.0 (2026-12-22)


### Features

- Added the identityOauthUsePortApp setting. On Hosted by Port GitLab installations it makes workflow identity propagation use Port's shared GitLab OAuth app instead of customer-provided credentials.


## 0.22.0 (2026-12-22)


### Features

- >-
    Normalize merge request __commits for software factory _pull_request (sha,
    authored_at, author_role, co_author_emails, is_merge) when enrichWithCommits
    is enabled. Custom JQ that read raw GitLab fields (for example id or
    authored_date) on __commits will break; use the normalized field names instead.
    is_merge follows parent_ids when GitLab returns them.


## 0.21.4 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.21.3 (2026-12-20)


### Bug Fixes

- Exclude non-review GitLab system notes from merge request __comments while keeping approval and review-state system notes


## 0.21.2 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.21.1 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.21.0 (2026-12-17)


### Breaking Changes

- >-
    Normalize merge request __comments for software factory: DiffNote items use
    __commentType review_comment (was review), and add __reviewState, __authorRole,
    and inline path/commit_sha where available


## 0.20.0 (2026-12-17)


### Features

- Added incremental sync for file, folder, skill and plugin kinds. Each run only reads projects updated since the last sync, and for each one compares the default branch from the first push after the cursor to its current tip, processing only the changed paths. A project falls back to a full listing when the diff cannot be trusted. Deletions are not processed incrementally; the next full resync removes them.


## 0.19.2 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.19.1 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.19.0 (2026-12-15)


### Features

- >-
    Add enrichWithHeadChecks on merge-request to attach head_pipeline detail on
    resync and derive factory-oriented __checksSummary.


## 0.18.28 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.18.27 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.18.26 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.18.25 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.18.24 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.18.23 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.18.22 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.18.21 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.18.20 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.18.19 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.18.18 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.18.17 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.18.16 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.18.15 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.18.14 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.18.13 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.18.12 (2026-11-24)


### Bug Fixes

- Skip OAuth provider registration when vault type is port (SaaS); provider registration is handled externally in this mode.


## 0.18.11 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.18.10 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.18.9 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.18.8 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.18.7 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.18.6 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.18.5 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.18.4 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.18.3 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.18.2 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.18.1 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.18.0 (2026-11-12)


### Features

- Wire GitLab into the centralized rate limiter. The integration token has one Redis pool per GitLab host, admission runs before each retry, and the local limiter stays as the fallback.


## 0.17.12 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.17.11 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.17.10 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.17.9 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.17.8 (2026-11-09)


### Improvements

- Released an empty version to trigger a new build


## 0.17.7 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.17.6 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.17.5 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.17.4 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.17.3 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.17.2 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.17.1 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.17.0 (2026-10-29)


### Features

- Added incremental sync for project (last_activity_after), issue, merge-request, pipeline, and deployment (updated_after) using the Ocean cursor, plus in-run caching of group and project listings


## 0.16.12 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.16.11 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.16.10 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.16.9 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.16.8 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.16.7 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.16.6 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.16.5 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.16.4 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.16.3 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.16.2 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.16.1 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.16.0 (2026-10-18)


### Features

- Added an opt-in `includeSkillFolder` selector to the `skill` kind that bundles every text file in the skill folder into `skill.files` as a list of `{path, content}`, on both resync and push webhooks. Skills whose SKILL.md and folder files exceed 1MB in total are skipped with a warning.


## 0.15.8 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.15.7 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.15.6 (2026-10-12)


### Bug Fixes

- Fixed file-kind live events not deleting entities when an item is removed from a file that uses itemsToParse. Modified files now fetch content from the before commit as deletes and the after commit as upserts.


## 0.15.5 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.15.4 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 0.15.3 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 0.15.2 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 0.15.1 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 0.15.0 (2026-10-04)


### Features

- Added identity propagation for GitLab actions. The integration registers its own OAuth app (identityOauthClientId/identityOauthClientSecret) so actions can run as the triggering user. Authorize and token URLs are derived from gitlabHost.


## 0.14.4 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 0.14.3 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 0.14.2 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 0.14.1 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 0.14.0 (2026-09-30)


### Features

- Added set_merge_request_comment_reaction action for emoji reactions on MR comments


## 0.13.0 (2026-09-30)


### Improvements

- Changed the default file `searchStrategy` to `repositoryTree` for complete path-based discovery. `groupSearch` and `projectSearch` remain available but rely on GitLab's Search API, which does not guarantee 100% completeness — see https://docs.gitlab.com/user/search/advanced_search/#known-issues


## 0.12.4 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 0.12.3 (2026-09-28)


### Bug Fixes

- Stop logging the full webhook payload once per registered processor on every incoming webhook. Payload logging is already handled by Ocean core behind the events_debug_logging flag.


## 0.12.2 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 0.12.1 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 0.12.0 (2026-09-22)


### Features

- Added optional enrichWithCommits and enrichWithReviewDiscussion selectors on merge-request to attach raw GitLab commits and notes during resync
- Added create_merge_request_comment action to post notes on GitLab merge requests
- Added an update_merge_request action that updates a GitLab merge request


## 0.11.4 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 0.11.3 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 0.11.2 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 0.11.1 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 0.11.0 (2026-09-14)


### Features

- Added a create_merge_request action that creates a GitLab merge request


## 0.10.1 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 0.10.0 (2026-09-09)


### Improvements

- Added status labels to the trigger_pipeline action, so Port shows when a pipeline is being triggered, running, or finished with its GitLab status


## 0.9.47 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 0.9.46 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 0.9.45 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 0.9.44 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 0.9.43 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 0.9.42 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 0.9.41 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 0.9.40 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 0.9.39 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 0.9.38 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 0.9.37 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 0.9.36 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 0.9.35 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 0.9.34 (2026-08-25)


### Bug Fixes

- Fixed repository tree file resync crashing when GitLab projects have no default branch.


## 0.9.33 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 0.9.32 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 0.9.31 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 0.9.30 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 0.9.29 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 0.9.28 (2026-08-17)


### Improvements

- Add missing Field titles and descriptions required by PortAppConfig schema validation.


## 0.9.27 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 0.9.26 (2026-08-16)


### Improvements

- Add title and description metadata to the GitLab v2 file selector.


## 0.9.25 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 0.9.24 (2026-08-16)


### Bug Fixes

- Retry file content fetch with the project's default branch when a stale ref from GitLab search returns empty, fixing 404 errors on renamed or deleted branches.


## 0.9.23 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 0.9.22 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 0.9.21 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 0.9.20 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 0.9.19 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 0.9.18 (2026-08-11)


### Bug Fixes

- Fixed file kind resync aborting when a single repository returns 400 or 404 on project blob search; that repo is now skipped so remaining repositories continue syncing


## 0.9.17 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 0.9.16 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 0.9.15 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 0.9.14 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 0.9.13 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 0.9.12 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 0.9.11 (2026-08-05)


### Bug Fixes

- Fixed GitLab file live events to ignore non-default branch pushes, keeping file-kind webhook behavior consistent with default-branch-only resync discovery.
- Fixed GitLab webhook matching to ignore non-GitLab webhook requests instead of failing when the `x-gitlab-event` header is missing.


## 0.9.10 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 0.9.9 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.9.8 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 0.9.7 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 0.9.6 (2026-07-30)


### Bug Fixes

- Fixed the `file` kind's `file://` reference resolution so an absolute-path URI (`file:///...`) is left unresolved instead of being requested with a leading slash, and made resolution of a `file://` reference best-effort: a failed fetch (e.g. HTTP 400 or transport error) is now logged and the reference is left unresolved instead of aborting the entire `file` kind resync.


## 0.9.5 (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 0.9.4 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 0.9.3 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 0.9.2 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 0.9.1 (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 0.9.0 (2026-07-26)


### Features

- Added `skill` and `plugin` kinds (Agent Skills / agent plugin packages)


### Improvements

- Skill/plugin push webhooks only process the project default branch, and ignore branch deletes
- File/skill/plugin push webhooks resolve changed paths from the repository compare API, falling back to the (capped) payload commits list
- Skill and plugin discovery always walks the repository tree with the configured glob patterns
- Repository tree discovery scopes walks to each pattern's fixed path prefix and matches multiple globs per repository in a single minimized set of walks


## 0.8.16 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 0.8.15 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 0.8.14 (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 0.8.13 (2026-07-23)


### Bug Fixes

- Fixed `reportPipelineStatus=false` incorrectly completing `trigger_pipeline` runs immediately instead of leaving them in progress, aligning behavior with the GitHub integration's `reportWorkflowStatus` (the run stays in progress until externally updated, e.g. via a CI job calling back into Port).


## 0.8.12 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 0.8.11 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 0.8.10 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 0.8.9 (2026-07-22)


### Improvements

- Added the `repositoryTree` search strategy to the file kind, which discovers files by walking the Git repository tree instead of the GitLab search API. It does not depend on the search index, so it returns complete and consistent results even when search is stale or disabled, at the cost of being slower.


## 0.8.8 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 0.8.7 (2026-07-21)


### Improvements

- Replaces the parameterized webhook route /hook/{group_id} with a static /webhook path


## 0.8.6 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 0.8.5 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 0.8.4 (2026-07-21)


### Bug Fixes

- Fix group search fallback to recognize multiple GitLab error messages when blob scope is unavailable


## 0.8.3 (2026-07-21)


### Improvements

- Upgraded integration dependencies (#1)


## 0.8.2 (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 0.8.1 (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


## 0.8.0 (2026-07-19)


### Features

- Added `searchStrategy` to GitLab file selectors, allowing project-level file search to be selected explicitly for broad repository scans.


## 0.7.62 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.3


## 0.7.61 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.2


## 0.7.60 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.1


## 0.7.59 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.45.0


## 0.7.58 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.44.14


## 0.7.57 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.13


## 0.7.56 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.12


## 0.7.55 (2026-07-13)


### Improvements

- Bumped ocean version to ^0.44.11


## 0.7.54 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.10


## 0.7.53 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.9


## 0.7.52 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.8


## 0.7.51 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.7


## 0.7.50 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.6


## 0.7.49 (2026-07-02)


### Improvements

- Bumped ocean version to ^0.44.5


## 0.7.48 (2026-06-30)


### Improvements

- Bumped ocean version to ^0.44.4


## 0.7.47 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.3


## 0.7.46 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.2


## 0.7.45 (2026-06-24)


### Features

- Added project-level webhook registration for GitLab projects in personal namespaces, enabling live events for projects not belonging to any group


## 0.7.44 (2026-06-25)


### Improvements

- Bumped ocean version to ^0.44.1


## 0.7.43 (2026-06-25)


### Improvements

- All Pydantic imports modified to v1 in order to allow for gradual migration to v2


## 0.7.42 (2026-06-22)


### Improvements

- Bumped ocean version to ^0.43.19


## 0.7.41 (2026-06-21)


### Features

- Added `trigger_pipeline` workflow action node to trigger GitLab CI/CD pipelines from Port workflows and report pipeline completion status back to Port

### Bug Fixes

- Fixed 403/404 responses on non-GET requests being swallowed as empty dicts instead of raising
- Fixed `pipelineVariables: null` and non-dict jq output causing crashes in `TriggerPipelineExecutor`
- Fixed `reportPipelineStatus=false` leaving runs stuck in IN_PROGRESS indefinitely


## 0.7.40 (2026-06-18)


### Features

- Added `trigger_pipeline` method to `GitLabClient` to trigger CI/CD pipelines via the GitLab API
- Added `get_rate_limit_status` method to `GitLabClient` to expose current rate-limit state


## 0.7.39 (2026-06-15)


### Improvements

- Added `deployment` kind to sync CI/CD deployment records into Port


## 0.7.38 (2026-06-15)


### Improvements

- Bumped ocean version to ^0.43.18


## 0.7.37 (2026-06-11)


### Improvements

- Bumped ocean version to ^0.43.17


## 0.7.36 (2026-06-09)


### Improvements

- Bumped ocean version to ^0.43.16


## 0.7.35 (2026-06-07)


### Improvements

- Bumped ocean version to ^0.43.15


## 0.7.34 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.14


## 0.7.33 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.13


## 0.7.32 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.12


## 0.7.31 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.11


## 0.7.30 (2026-06-01)


### Improvements

- Add `apiQueryParams` and `pipelineQueryParams` to pipeline and jobs kinds to help filter fetched pipelines


## 0.7.29 (2026-06-01)


### Improvements

- Bumped ocean version to ^0.43.10


## 0.7.28 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.9


## 0.7.27 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.8


## 0.7.26 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.7


## 0.7.25 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.6


## 0.7.24 (2026-05-29)


### Improvements

- Bumped ocean version to ^0.43.4


## 0.7.23 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.3


## 0.7.22 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.2


## 0.7.21 (2026-05-26)


### Improvements

- Bumped ocean version to ^0.43.1


## 0.7.20 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.43.0


## 0.7.19 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.11


## 0.7.18 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.10


## 0.7.17 (2026-05-24)


### Improvements

- Bumped ocean version to ^0.42.9


## 0.7.16 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.8


## 0.7.15 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.7


## 0.7.14 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.6


## 0.7.13 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.5


## 0.7.12 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.4


## 0.7.11 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.3


## 0.7.10 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.2


## 0.7.9 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.1


## 0.7.8 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.0


## 0.7.7 (2026-05-13)


### Improvements

- Bumped ocean version to ^0.41.9


## 0.7.6 (2026-05-12)


### Improvements

- Bumped ocean version to ^0.41.8


## 0.7.5 (2026-05-07)


### Improvements

- Bumped ocean version to ^0.41.7


## 0.7.4 (2026-04-30)


### Improvements

- Bumped ocean version to ^0.41.6


## 0.7.3 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.7.2 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.7.1 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.4


## 0.7.0 (2026-04-23)


### Features

- Added support for `branch` kind, enabling scheduled syncing of GitLab branches
- Added live event updates for `branch` kind via webhooks


## 0.6.21 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.3


## 0.6.20 (2026-04-22)


### Improvements

- Add 500 internal server errors to retry status codes


## 0.6.19 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.2


## 0.6.18 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.1


## 0.6.17 (2026-04-20)


### Improvements

- Bumped ocean version to ^0.41.0


## 0.6.16 (2026-04-19)


### Features

- Added support for project members (direct and inherited) via a new `project-with-members` kind, using GitLab's `/projects/:id/members` and `/projects/:id/members/all` API endpoints


## 0.6.15 (2026-04-16)


### Improvements

- Bumped ocean version to ^0.40.7


## 0.6.14 (2026-04-15)


### Improvements

- Bumped ocean version to ^0.40.6


## 0.6.13 (2026-04-12)


### Improvements

- Bumped ocean version to ^0.40.5


## 0.6.12 (2026-04-09)


### Bug Fixes

- Fix silent under-ingestion of projects and groups by reverting `includeOnlyActiveProjects` and `includeOnlyActiveGroups` selectors to default to unset (`None`) instead of `false`, which was causing unintended active-status filtering on GitLab API requests


## 0.6.11 (2026-04-09)


### Improvements

- Bumped ocean version to ^0.40.4


## 0.6.10 (2026-04-08)


### Improvements

- Bumped ocean version to ^0.40.3


## 0.6.9 (2026-04-07)


### Improvements

- Added explicit Literal kind definitions and removed bare ResourceConfig from the union
- Added title/description metadata to selector fields in GitlabPortAppConfig for improved schema validation compliance
- Renamed field titles from "Attached files" and "Additional files" to "Included Files" for consistency across ProjectSelectorandGitLabFilesSelector


## 0.6.8 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.2


## 0.6.7 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.1


## 0.6.6 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.0


## 0.6.5 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.39.1


## 0.6.4 (2026-04-05)


### Improvements

- Fall back to repository-level search when the `blobs` scope is unavailable for group search (e.g. when GitLab advanced search is not enabled)


## 0.6.3 (2026-04-05)


### Improvements

- Bumped ocean version to ^0.39.0


## 0.6.2 (2026-03-30)


### Improvements

- Bumped ocean version to ^0.38.27


## 0.6.1 (2026-03-25)


### Improvements

- Bumped ocean version to ^0.38.24


## 0.6.0 (2026-03-24)


### Improvements

- Renamed `included files` to `Additional files`


## 0.5.69 (2026-03-24)


### Improvements

- Bumped ocean version to ^0.38.23


## 0.5.68 (2026-03-22)


### Improvements

- Bumped ocean version to ^0.38.22


## 0.5.67 (2026-03-20)


### Bug Fixes

- Fix search query for file kind


## 0.5.66 (2026-03-19)


### Improvements

- Bumped ocean version to ^0.38.21


## 0.5.65 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.20


## 0.5.64 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.19


## 0.5.63 (2026-03-16)


### Improvements

- Refactored includedFiles enrichment to use strategy-based architecture with dedicated enricher, fetcher, and strategy components for better maintainability and consistency with other integrations


## 0.5.62 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.18


## 0.5.61 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.17


## 0.5.60 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.16


## 0.5.59 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.14


## 0.5.58 (2026-03-12)


### Improvements

- Bumped ocean version to ^0.38.12
- Updated `_search` method signature to accept `field` to align with the base `JQEntityProcessor` interface


## 0.5.57 (2026-03-11)


### Improvements

- Bumped ocean version to ^0.38.11


## 0.5.56 (2026-03-10)


### Improvements

- Bumped ocean version to ^0.38.10


## 0.5.55 (2026-03-09)


### Improvements

- Bumped ocean version to ^0.38.9


## 0.5.54 (2026-03-08)


### Improvements

- Bumped ocean version to ^0.38.7


## 0.5.53 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.6


## 0.5.52 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.5


## 0.5.51 (2026-03-02)


### Improvements

- Bumped ocean version to ^0.38.4


## 0.5.50 (2026-03-02)


### Improvements

- Fall back to project-level file search when groups are inaccessible


## 0.5.49 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.3


## 0.5.48 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.2


## 0.5.47 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.1


## 0.5.46 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.0


## 0.5.45 (2026-02-25)


### Improvements

- Bumped ocean version to ^0.37.3


## 0.5.44 (2026-02-24)


### Improvements

- Bumped ocean version to ^0.37.2


## 0.5.43 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.1


## 0.5.42 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.0


## 0.5.41 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.36.0


## 0.5.40 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.35.8


## 0.5.39 (2026-02-15)


### Features

- Added `searchQueries` selector to `ProjectSelector` for enriching projects with search query results (e.g., checking if a file exists via GitLab search API)
- Results are stored under `__searchQueries[<name>]` as a boolean, accessible in JQ mappings
- Added deprecation warning when using `search://` prefix in mappings; use `searchQueries` selector instead


## 0.5.38 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.7


## 0.5.37 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.6


## 0.5.36 (2026-02-12)


### Improvements

- Bumped ocean version to ^0.35.5


## 0.5.35 (2026-02-09)


### Features

- Added `includedFiles` selector for project entities to fetch file contents (e.g. README.md, CODEOWNERS) during enrichment and expose them under `__includedFiles` in the raw data
- Added deprecation warning when using `file://` prefix in mappings, guiding users to migrate to the new `includedFiles` selector


## 0.5.34 (2026-02-09)


### Improvements

- Implemented `GitLabRateLimiter` with proactive rate limit tracking
- Added support for GitLab rate limit response headers (`RateLimit-Remaining`, `RateLimit-Reset`, `RateLimit-Limit`)


## 0.5.33 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.4


## 0.5.32 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.3


## 0.5.31 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.1


## 0.5.30 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.0


## 0.5.29 (2026-01-29)


### Bug Fixes

- Fixed null handling in port config mappings for language and project fields to prevent errors when fields are missing


## 0.5.28 (2026-01-29)


### Improvements

- Bumped ocean version to ^0.34.0


## 0.5.27 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.1


## 0.5.26 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.0


## 0.5.25 (2026-01-26)


### Improvements

- Bumped ocean version to ^0.32.17


## 0.5.24 (2026-01-22)


### Improvements

- Bumped ocean version to ^0.32.16


## 0.5.23 (2026-01-21)


### Improvements

- Bumped ocean version to ^0.32.15


## 0.5.22 (2026-01-20)


### Improvements

- Bumped ocean version to ^0.32.14


## 0.5.21 (2026-01-16)


### Improvements

- Bumped ocean version to ^0.32.13


## 0.5.20 (2026-01-15)


### Improvements

- Bumped ocean version to ^0.32.12


## 0.5.19 (2026-01-14)


### Improvements

- Bumped ocean version to ^0.32.11


## 0.5.18 (2026-01-11)


### Improvements

- Bumped ocean version to ^0.32.10


## 0.5.17 (2026-01-07)


### Improvements

- Enrich GROUP_WITH_MEMBERS kind with access level data


## 0.5.16 (2025-12-24)


### Improvements

- Bumped ocean version to ^0.32.9


## 0.5.15 (2025-12-23)


### Improvements

- Bumped ocean version to ^0.32.8


## 0.5.14 (2025-12-22)


### Improvements

- Bumped ocean version to ^0.32.7


## 0.5.13 (2025-12-18)


### Improvements

- Bumped ocean version to ^0.32.5


## 0.5.12 (2025-12-16)


### Improvements

- Added codeowners property to service blueprint with file:// mapping to sync CODEOWNERS file content from repositories


## 0.5.11 (2025-12-16)


### Improvements

- Bumped ocean version to ^0.32.4


## 0.5.10 (2025-12-15)


### Improvements

- Bumped ocean version to ^0.32.3


## 0.5.9 (2025-12-14)


### Improvements

- Bumped ocean version to ^0.32.2


## 0.5.8 (2025-12-10)


### Improvements

- Removed codeowners mapping and blueprint from integration default resources
- Removed folder kind from integration default


## 0.5.7 (2025-12-10)


### Improvements

- Bumped ocean version to ^0.32.1


## 0.5.6 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.32.0


## 0.5.5 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.7


## 0.5.4 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.6


## 0.5.3 (2025-12-08)


### Features

- Added support for filtering issues by `updated_after`, `state`, `non_archived`, `labels` and `issue_type` selectors
- Added support for filtering groups by active status using `include_only_active_groups` selector in `group` kind
- Added support for filtering projects by active status using `include_only_active_projects` selector in `project` kind
- Extended `folder` kind to support `include_only_active_projects` selector
- Extended `issue`, `group-with-members`, `file` and `merge-request` kinds to support `include_only_active_groups` selector


## 0.5.2 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.4


## 0.5.1 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.3


## 0.5.0 (2025-11-28)


### Improvements

- Added support for syncing folders from specific repositories and branches
- Added folder kind to integration default


## 0.4.4 (2025-12-07)


### Improvements

- Bumped ocean version to ^0.31.2


## 0.4.3 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.1


## 0.4.2 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.0
- Parse yaml with pyyaml, fix memory issue.


## 0.4.1 (2025-12-03)


### Improvements

- Bumped ocean version to ^0.30.7


## 0.4.0 (2025-11-17)


### Improvements

- Added support for ingesting CODEOWNERS files in the default mapping


## 0.3.28 (2025-12-01)


### Improvements

- Bumped ocean version to ^0.30.6


## 0.3.27 (2025-11-27)


### Improvements

- Bumped ocean version to ^0.30.5


## 0.3.26 (2025-11-26)


### Improvements

- Bumped ocean version to ^0.30.4


## 0.3.25 (2025-11-25)


### Improvements

- Bumped ocean version to ^0.30.3


## 0.3.24 (2025-11-24)


### Improvements

- Bumped ocean version to ^0.30.2


## 0.3.23 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.1


## 0.3.22 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.0


## 0.3.21 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.29.10


## 0.3.20 (2025-11-20)


### Improvements

- Bumped ocean version to ^0.29.9


## 0.3.19 (2025-11-19)


### Improvements

- Bumped ocean version to ^0.29.8


## 0.3.18 (2025-11-18)


### Improvements

- Bumped ocean version to ^0.29.7


## 0.3.17 (2025-11-17)


### Improvements

- Bumped ocean version to ^0.29.6


## 0.3.16 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.5


## 0.3.15 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.4


## 0.3.14 (2025-11-09)


### Bug Fixes

- Fix Resolve File References feature on array content yaml file


## 0.3.13 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.3


## 0.3.12 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.3


## 0.3.11 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.2


## 0.3.10 (2025-11-06)


### Bug Fixes

- Fix async stream tried to be read in a sync context in file kind


## 0.3.9 (2025-11-06)


### Improvements

- Bumped ocean version to ^0.29.1


## 0.3.8 (2025-11-04)


### Improvements

- Bumped ocean version to ^0.29.0


## 0.3.7 (2025-11-02)


### Bug Fixes

- Fix pagination bug in get_parent_groups that was creating duplicate webhooks for child groups


## 0.3.6 (2025-11-02)


### Improvements

- Bumped ocean version to ^0.28.19


## 0.3.5 (2025-10-27)


### Improvements

- Bumped ocean version to ^0.28.18


## 0.3.4 (2025-10-26)


### Improvements

- Bumped ocean version to ^0.28.17


## 0.3.3 (2025-10-21)


### Improvements

- Bumped ocean version to ^0.28.16


## 0.3.2 (2025-10-20)


### Features

- Added live events for `tag` and `release` kinds


## 0.3.1 (2025-10-20)


### Improvements

- Bumped ocean version to ^0.28.15


## 0.3.0 (2025-10-16)


### Features

- Added support for `releases` and `tags` kinds


## 0.2.38 (2025-10-15)


### Breaking Changes

- Add memory optimizations and alignment with itemsToParse streaming for file kind
- File kind mappings which previously assumed an object shape for file content, now to be updated to account for an array. See the updated examples for guidance - [GitLab v2 — Files and file contents](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/git/gitlab-v2/examples#files-and-file-contents)


## 0.2.37 (2025-10-15)


### Improvements

- Bumped ocean version to ^0.28.14


## 0.2.36 (2025-09-30)


### Improvements

- Add refresh token mid session


## 0.2.35 (2025-09-30)


### Improvements

- Bumped ocean version to ^0.28.12


## 0.2.34 (2025-09-28)


### Improvements

- Bumped ocean version to ^0.28.11


## 0.2.33 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.9


## 0.2.32 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.8


## 0.2.31 (2025-09-25)


### Improvements

- You can now choose to include inherited members during ingestion by using the `includeInheritedMembers` selector.


## 0.2.30 (2025-09-17)


### Improvements

- Bumped ocean version to ^0.28.7


## 0.2.29 (2025-09-16)


### Improvements

- Bumped ocean version to ^0.28.5


## 0.2.28 (2025-09-10)


### Improvements

- Bumped ocean version to ^0.28.4


## 0.2.27 (2025-09-08)


### Improvements

- Bumped ocean version to ^0.28.3


## 0.2.26 (2025-09-05)


### Improvements

- Enrich pipelines with project data when resyncing pipelines.


## 0.2.25 (2025-08-31)


### Features

- Added configurable access control with `GitlabVisibilityConfig` allowing configuration of GitLab access levels
- Replaced hardcoded `owned` parameter with flexible `params` system
- Removed hardcoded `DEFAULT_MIN_ACCESS_LEVEL = 30`


## 0.2.24 (2025-08-28)


### Improvements

- Bumped ocean version to ^0.28.2


## 0.2.23 (2025-08-27)


### Improvements

- Bumped ocean version to ^0.28.1


## 0.2.22 (2025-08-25)


### Improvements

- Bumped ocean version to ^0.28.0


## 0.2.21 (2025-08-24)


### Improvements

- Bumped ocean version to ^0.27.10


## 0.2.20 (2025-08-20)


### Improvements

- Bumped ocean version to ^0.27.9


## 0.2.19 (2025-08-18)


### Improvements

- Bumped ocean version to ^0.27.8


## 0.2.18 (2025-08-17)


### Improvements

- Bumped ocean version to ^0.27.7


## 0.2.17 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.6


## 0.2.16 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.5


## 0.2.15 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.3


## 0.2.14 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.2


## 0.2.13 (2025-08-07)


### Improvements

- Bumped ocean version to ^0.27.1


## 0.2.12 (2025-08-05)


### Improvements

- Bumped ocean version to ^0.27.0


## 0.2.11 (2025-08-04)


### Improvements

- Bumped ocean version to ^0.26.3


## 0.2.10 (2025-08-03)


### Improvements

- Bumped ocean version to ^0.26.2


## 0.2.9 (2025-07-20)


### Improvements

- Bumped ocean version to ^0.26.1


## 0.2.8 (2025-07-16)


### Improvements

- Bumped ocean version to ^0.25.5


## 0.2.7 (2025-07-07)


### Improvements

- Bumped ocean version to ^0.25.0


## 0.2.6 (2025-07-02)


### Improvements

- Bumped ocean version to ^0.24.22


## 0.2.5 (2025-06-26)


### Improvements

- Implemented entity delete in port for file kind live events


## 0.2.4 (2025-06-30)


### Improvements

- Bumped ocean version to ^0.24.21


## 0.2.3 (2025-06-26)


### Improvements

- Bumped ocean version to ^0.24.20


## 0.2.2 (2025-06-25)


### Improvements

- Bumped ocean version to ^0.24.19


## 0.2.1 (2025-06-24)


### Improvements

- Bumped ocean version to ^0.24.18


## 0.2.0 (2025-06-23)


### Features

- Added support for Project Webhook Processor, enabling handling of project creation and deletion events via webhooks in the GitLab integration.


## 0.1.39 (2025-06-23)


### Improvements

- Bumped ocean version to ^0.24.17


## 0.1.38 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.16


## 0.1.37 (2025-06-22)


### Improvements

- Upgraded integration requests dependency (#1)


## 0.1.36 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.15


## 0.1.35 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.1.34 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.1.33 (2025-06-17)


### Improvements

- Added filtering for top-level groups in group search
- Updated webhook creation to only fetch groups owned by the authenticated user


## 0.1.32 (2025-06-16)


### Improvements

- Bumped ocean version to ^0.24.11


## 0.1.31 (2025-06-15)


### Improvements

- Bumped ocean version to ^0.24.10


## 0.1.30 (2025-06-09)


### Improvements

- Added support for ingesting merge requests in different states (opened, closed, merged) through a new state selector configuration, allowing users to specify which merge request states they want to track


## 0.1.29 (2025-06-11)


### Improvements

- Changed job fetching to use pipeline context instead of project context to establish proper parent-child relationships between pipelines and jobs


## 0.1.28 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.8


## 0.1.27 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.7


## 0.1.26 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.6


## 0.1.25 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.5


## 0.1.24 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.4


## 0.1.23 (2025-06-08)


### Improvements

- Bumped ocean version to ^0.24.3


## 0.1.22 (2025-06-05)


### Bug Fixes

- Graceful handling of HTTP error codes (401, 403, 404) to prevent resync failures


## 0.1.21 (2025-06-04)


### Improvements

- Bumped ocean version to ^0.24.2


## 0.1.20 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.1


## 0.1.19 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.0


## 0.1.18 (2025-06-01)


### Improvements

- transfer the integration to GA phase


## 0.1.17 (2025-06-01)


### Improvements

- Bumped ocean version to ^0.23.5


## 0.1.16 (2025-05-29)


### Improvements

- Bumped ocean version to ^0.23.4


## 0.1.15 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.3


## 0.1.14 (2025-05-28)


### Improvements

- Added Helm deployment method override configuration to spec.yaml


## 0.1.13 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.2


## 0.1.12 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.1


## 0.1.11 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.0


## 0.1.10 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.12


## 0.1.9 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.11


## 0.1.8 (2025-05-20)


### Improvements

- Bumped ocean version to ^0.22.10


## 0.1.7 (2025-05-19)


### Improvements

- Bumped ocean version to ^0.22.9


## 0.1.5 (2025-05-15)


### Improvements

- Bumped ocean version to ^0.22.8


## 0.1.4 (2025-05-12)


### Improvements

- Bumped ocean version to ^0.22.7


## 0.1.3 (2025-05-06)


### Improvements

- Bumped ocean version to ^0.22.6


## 0.1.2 (2025-04-28)


### Improvements

- Added title to the integration to be viewed in the data sources page


## 0.1.1 (2025-04-27)


### Bug Fixes

- Resolved "h11 accepts some malformed Chunked-Encoding bodies" h11 vulnerability

### Improvements

- Bumped ocean version to ^0.22.5


## 0.1.0 (2025-23-04)


### Improvements

- Bumped integration version from beta to GA


## 0.1.2-beta (2025-04-17)


### Improvements

- Adds Groups, Members and Merge Requests to integration defaults


## 0.1.1-beta (2025-04-17)


### Bug Fixes

- Fixed integration icon


## 0.1.0-beta (2025-04-15)


### Improvements

- Bumped integration version from dev to beta


## 0.1.13-dev (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.4


## 0.1.12-dev (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.3
- Updated service blueprint schema with new fields:
  - readme (markdown format)
  - language
  - slack (URL format)
  - tier (enum with colors)
- Removed description and defaultBranch fields from service blueprint


## 0.1.11-dev (2025-04-14)


### Improvements

- Enhanced webhook processing with `GitlabLiveEventsProcessorManager` to utilize the `GitManipulationHandler` for Entity Processing

### Bug Fixes

- Renamed 'hook' class attribute to 'hooks' in file and folder webhook processors


## 0.1.10-dev (2025-04-14)


### Features

- Added support for pipeline and job kinds

### Improvements

- Added email field to group member enrichment for better user identification


## 0.1.9-dev (2025-04-14)


### Features

- Add support for gitlab members


## 0.1.8-dev (2025-04-14)


### Features

- Added support for live events for folder kind


## 0.1.7-dev (2025-04-14)


### Improvements

- Added support for resolving `file://` references in parsed JSON and YAML files.


## 0.1.6-dev (2025-04-09)


### Features

- Added support for live events for file kind

### Improvements

- Added file enrichment
- Added filtering for merge requests
- Enhanced concurrency control

### Bug Fixes

- Updated default branch from "default" to "main" in FilesResourceConfig


## 0.1.5-dev (2025-04-09)


### Features

- Added support for folder kind


## 0.1.4-dev (2025-04-08)


### Features

- Added support for file kind


## 0.1.3-dev (2025-04-07)


### Improvements

- Bumped ocean version to ^0.22.2


## 0.1.2-dev (2025-04-03)


### Features

- Added support for live events


## 0.1.1-dev (2025-04-03)


### Improvements

- Bumped ocean version to ^0.22.1


## 0.1.0-dev (2025-02-27)


### Features

- Initial release of the GitLab v2 integration
- Support for syncing:
  - Groups
  - Projects
  - Issues
  - Merge Requests
