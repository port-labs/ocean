# Changelog - Ocean - github

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 6.40.1 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 6.40.0 (2026-12-31)


### Improvements

- Added the includeCiAgents selector to workflow-run, which attaches the AI agents of each run's workflow file under __ci_agent_external_ids


## 6.39.0 (2026-12-31)


### Improvements

- Aligned the default blueprints and mapping with the defaults Port creates when it sets up the integration, so new installations start with the same data model. Added the githubUser and githubTeam blueprints, along with pull request timing fields


## 6.38.5 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 6.38.4 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 6.38.3 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 6.38.2 (2026-12-28)


### Bug Fixes

- Ask the user to sign in again, instead of failing the run, when GitHub rejects their token in the workflow dispatch and external custom properties actions


## 6.38.1 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 6.38.0 (2026-12-28)


### Features

- Added an `includeJobs` selector to the `workflow-run` kind and a `job_display_name` field to `ci-agent`, and changed per-job `ci-agent` identifiers to `org/repo/path:job`


## 6.37.1 (2026-12-28)


### Bug Fixes

- Fetch workflow runs for every page of a repository's workflows instead of only the last page


## 6.37.0 (2026-12-28)


### Features

- Added a cancel_workflow_run action, enabling GitHub workflow runs to be cancelled from Port.


## 6.36.8 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 6.36.7 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 6.36.6 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 6.36.5 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 6.36.4 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 6.36.3 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 6.36.2 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 6.36.1 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 6.36.0 (2026-12-22)


### Features

- `ci-agent` kind now also detects agent CLIs run headless in `run:` steps (Claude, Codex, Gemini, Copilot, Cursor), compiled GitHub Agentic Workflows (`.lock.yml`) and jobs that assign the Copilot coding agent, and records `workflow_dispatch` inputs and `repository_dispatch` types
- `ci-agent` kind now also detects repository scripts that import an agent SDK (Claude Agent SDK, Vercel AI SDK, Pydantic AI) and local composite actions wrapping an agent, and enriches GitHub Agentic Workflows from their `.md` source. These files are fetched on demand from the synced branch, and a change to one of them re-reads the repository's workflows on incremental resync


## 6.35.0 (2026-12-22)


### Features

- New Hosted by Port GitHub installations now use the GitHub App's own OAuth client id and secret for workflow identity propagation.


## 6.34.1 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 6.34.0 (2026-12-17)


### Features

- Added `ci-agent` kind to catalog AI agents running in GitHub Actions workflows (Claude Code, Claude Code Security Review, Codex, Gemini CLI) and Copilot custom agent profiles under `.github/agents`


## 6.33.1 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 6.33.0 (2026-12-17)


### Features

- Added `ci-agent` kind to catalog AI agents running in GitHub Actions workflows (Claude Code, Claude Code Security Review, Codex, Gemini CLI) and Copilot custom agent profiles under `.github/agents`


## 6.32.0 (2026-12-17)


### Features

- Added a create_repository action that creates a repository in a GitHub organization (private by default) and returns its id, full name and URL


## 6.31.1 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 6.31.0 (2026-12-17)


### Features

- Attach pull request commits under __commits with includeCommits, using the REST list commits API for api rest and a separate GraphQL commits query for api graphql


## 6.30.0 (2026-12-16)


### Features

- Add includeReviewAndCheckStatus to attach pull request reviewDecision and checksStatus for detecting changes requested and CI failures


## 6.29.4 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 6.29.3 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 6.29.2 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 6.29.1 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 6.29.0 (2026-12-09)


### Features

- Attach pull request comments with includeComments, keep empty-body reviews, and refresh comments on pull request webhooks


## 6.28.12 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 6.28.11 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 6.28.10 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 6.28.9 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 6.28.8 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 6.28.7 (2026-12-07)


### Bug Fixes

- When includeRequiredChecksStatus is enabled, skip the required checks GraphQL enrichment for draft, closed and merged pull requests, so it only costs API quota for open pull requests that are ready for review.


## 6.28.6 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 6.28.5 (2026-12-03)


### Features

- Added the in-flight concurrency hooks to the GitHub rate limit wrapper, so the REST and GraphQL in-flight caps apply while the Redis rate limiter is on.


## 6.28.4 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 6.28.3 (2026-11-30)


### Improvements

- Self-service action inputs now extend Ocean core AbstractActionInput for consistent validation errors.


## 6.28.2 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 6.28.1 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 6.28.0 (2026-11-29)


### Features

- Added incremental sync for GitHub file, folder, skill and mcp kinds. An incremental run only reads repositories pushed since the last cursor, and for each one compares the branch tip at the cursor (taken from the repository's push activity) with its current tip, so a push the activity doesn't show yet is still included, processing only the changed paths. A file is also refreshed when one of its includedFiles changes, a skill with includeSkillFolder when any file in its folder changes, and a folder when any path inside it changes. A repository is read in whole when the comparison cannot be trusted (no activity reaching back to the cursor, a branch created or rewritten since, or 300+ changed files). Deletions are not processed incrementally; the next full resync removes them.


## 6.27.6 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 6.27.5 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 6.27.4 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 6.27.3 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 6.27.2 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 6.27.1 (2026-11-24)


### Bug Fixes

- Skip OAuth provider registration when vault type is port (SaaS); provider registration is handled externally in this mode.


## 6.27.0 (2026-11-23)


### Features

- Add required_checks_failed_at to pull requests when includeRequiredChecksStatus is enabled. It is when the latest failing required check finished, so a consumer can tell the failure of a re-run from a failure of an earlier run on the same commit, which GitHub keeps reporting until the re-run's check reports.


## 6.26.2 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 6.26.1 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 6.26.0 (2026-11-19)


### Features

- Added incremental sync for GitHub tags, branches and plugins. An incremental run only processes repositories pushed since the last cursor (creating, updating or deleting a tag or branch updates the repository's pushed_at) and fetches everything in them exactly as a full resync does. With repoSearch, the pushed repositories come from the live repository list, since the search index updates push times late, and one search per page of them checks which match the query. Branch protection rule changes are not pushes, so they are updated on the next full resync.


## 6.25.16 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 6.25.15 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 6.25.14 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 6.25.13 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 6.25.12 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 6.25.11 (2026-11-15)


### Bug Fixes

- Fix action runs (such as dispatch_workflow and refresh_pull_requests) staying In progress after a GitHub rate limit. The action rate limit pre-check kept using a stale remaining count after the rate limit window reset, which blocked all action workers indefinitely. Runs now proceed once the window has reset.


## 6.25.10 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 6.25.9 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 6.25.8 (2026-11-15)


### Features

- Validate each itemsToParse item in the File Kind validation check


## 6.25.7 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 6.25.6 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 6.25.5 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 6.25.4 (2026-11-12)


### Bug Fixes

- Fetch the latest 10 pull request reviews instead of the oldest 10 in the GraphQL pull request query, and return `submittedAt` and the reviewed commit (`commit.oid`) on each review.


## 6.25.3 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 6.25.2 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 6.25.1 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 6.25.0 (2026-11-09)


### Features

- Add includeRequiredChecksStatus and excludedRequiredChecks to the pull-request kind (api graphql only). Open pull requests expose required_checks_status, required_checks_failing, required_checks_pending and required_checks_sha, computed from only the checks required by branch protection or rulesets.


## 6.24.2 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 6.24.1 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 6.24.0 (2026-11-05)


### Features

- Wire GitHub REST and GraphQL into the centralized rate limiter. Admission runs before each retry, and the local limiter stays as the fallback.


## 6.23.1 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 6.23.0 (2026-11-05)


### Features

- Added a refresh_pull_requests action that refetches specific pull requests from GitHub and upserts them using the existing mapping


## 6.22.21 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 6.22.20 (2026-11-04)


### Bug Fixes

- Retry fetching the dispatched workflow run with backoff (up to ~45s) when GitHub returns 404 right after dispatch, instead of failing the action run with "Workflow run <id> not found", and report the workflow conclusion right away when the fetched run has already finished


## 6.22.19 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 6.22.18 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 6.22.17 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 6.22.16 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 6.22.15 (2026-10-28)


### Bug Fixes

- Fixed legacy dispatch_workflow tracking missing GitHub runs created in the same second as the poll timestamp.


## 6.22.14 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 6.22.13 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 6.22.12 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 6.22.11 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 6.22.10 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 6.22.9 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 6.22.8 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 6.22.7 (2026-10-21)


### Bug Fixes

- Enable EXTGLOB for folder path patterns matching sunset github-app


## 6.22.6 (2026-10-21)


### Improvements

- Clarify GitHub PAT and App probe auth failures for rate limits and invalid credentials


## 6.22.5 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 6.22.4 (2026-10-20)


### Improvements

- Changed the per-request "GitHub API request" info log to debug in order to reduce integration log volume. (#8593417)


## 6.22.3 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 6.22.2 (2026-10-20)


### Improvements

- Detect fine-grained PATs by documented format and fail clearly when a github_pat_ token is malformed


## 6.22.1 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 6.22.0 (2026-10-20)


### Features

- Added an opt-in `include_group_mappings` selector to the team kind that fetches the IdP groups mapped to each team via `GET /orgs/{org}/teams/{slug}/team-sync/group-mappings` and exposes them under `__group_mappings`. Supports organizations using GitHub Enterprise Cloud team synchronization (non-EMU). Team membership webhook events now also keep `__external_group` and `__group_mappings` on the upserted team when `include_external_group` or `include_group_mappings` is enabled.


## 6.21.5 (2026-10-20)


### Features

- Added org scope to spec file for test connection visual enrichment


## 6.21.4 (2026-10-20)


### Bug Fixes

- Fail the File Kind validation check when Port rejects the entity


## 6.21.3 (2026-10-19)


### Bug Fixes

- Fail the resync when the GitHub API returns 401 instead of ignoring the error, so invalid credentials surface as a failed sync and entities are preserved rather than deleted.


## 6.21.2 (2026-10-19)


### Improvements

- Supply GitHub-specific compact live-event log identifiers via get_live_event_log_identifiers on webhook processors when dual-gated payload logging is enabled in Ocean core.


## 6.21.1 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 6.21.0 (2026-10-18)


### Features

- Added an opt-in `includeSkillFolder` selector to the `skill` kind that bundles every text file in the skill folder into `skill.files` as a list of `{path, content}`, on both resync and push webhooks. Skills whose SKILL.md and folder files exceed 1MB in total are skipped with a warning.


## 6.20.2 (2026-10-18)


### Bug Fixes

- Fix folder live events so unset repo branch matches the default branch only


## 6.20.1 (2026-10-15)


### Bug Fixes

- Fix workflow incremental sync missing YAML edits by gating only on repository `pushed_since` and fetching all workflows for those repos. Workflow `updated_at` often does not change when `.github/workflows` files are committed, so filtering on it dropped real changes.


## 6.20.0 (2026-10-14)


### Features

- Added Pull Request comment actions (create, edit, delete), enabling Port Workflows to manage GitHub Pull Request comments directly


## 6.19.0 (2026-10-14)


### Bug Fixes

- Validate that a configured GitHub organization is accessible during PAT probe mode, preventing false positives for invalid or inaccessible orgs.

### Features

- Discover agent plugins at any directory depth and emit one plugin entity per plugin root.
Repository-root plugins keep an empty path so existing identifiers stay stable, marketplace files no longer create
entities on their own, and selector.maxDepth can cap how deep discovery searches
- Add incremental sync for workflows. Incremental runs only list repositories pushed since the cursor
(sorted by push time with early stop, or a `pushed:>=` search qualifier when `repoSearch` is set) and fetch workflows
for those repositories


## 6.18.3 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 6.18.2 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 6.18.1 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 6.18.0 (2026-10-11)


### Features

- Fetch Dependabot, code-scanning, and secret-scanning alerts via org-level endpoints (one paginated stream per organization) with T2 updated_at cutoff; fall back to per-repo for User accounts.


## 6.17.6 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 6.17.5 (2026-10-11)


### Improvements

- Log a structured GitHub API request entry with http_request for per-resync HTTP volume in integration logs.


## 6.17.4 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 6.17.3 (2026-10-07)


### Improvements

- Include the MCP kind in GitHub test-connection (probe) permission checks


## 6.17.2 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 6.17.1 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 6.17.0 (2026-10-04)


### Features

- Added identity propagation for GitHub actions. The integration registers its own OAuth app (identityOauthClientId/identityOauthClientSecret) so actions can run as the triggering user. Workflow dispatch completion tracking matches user-triggered runs, and external custom property actions keep using the GitHub App installation token because `/orgs/{org}/properties/installations/values` requires installation permissions. User OAuth tokens also get per-credential rate-limit scopes so one user's quota exhaustion no longer stalls other users or the integration PAT.


## 6.16.6 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 6.16.5 (2026-10-04)


### Bug Fixes

- Fix GitHub 403 tree-fetch handling to preserve entities during outages (PORT-18430). Raise GitHubTreeFetchError on 403 permission errors to signal reconciliation guard and prevent entity deletion during API outages.


## 6.16.4 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 6.16.3 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 6.16.2 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 6.16.1 (2026-09-30)


### Improvements

- Added workflow node outputs (issueNumber, issueId, issueUrl) to the create_issue action


## 6.16.0 (2026-09-29)


### Features

- Enabled test connection so Port can run connection health probes for this integration.


## 6.15.3 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 6.15.2 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 6.15.1 (2026-09-27)


### Bug Fixes

- Ensure GitHub rate limiter waits at least 1s after reset to avoid burning retries with sleep(0)


## 6.15.0 (2026-09-24)


### Features

- Add incremental sync (T2 client-side cutoff) for secret-scanning-alerts using updated_at and optional updatedSince selector.


## 6.14.5 (2026-09-24)


### Features

- Improved collaborator live event accuracy by handling team removed_from_repository and membership removed events, ensuring collaborator entities are updated when team repo access is revoked or members leave a team


## 6.14.4 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 6.14.3 (2026-09-22)


### Bug Fixes

- Fix GitHub 403 tree-fetch handling to preserve entities during outages (PORT-18430). Raise GitHubTreeFetchError on 403 so reconciliation does not treat permission/outage failures as an empty catalog; other HTTP statuses keep existing client behavior.


## 6.14.2 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 6.14.1 (2026-09-22)


### Improvements

- Added time-based selectors for incremental-sync kinds and ignore them during incremental runs so the stored cursor controls the sync window


## 6.14.0 (2026-09-21)


### Features

- Added organization live events for lifecycle changes (deleted, renamed), enabling immediate entity updates on org rename or removal
- Added pull request CRUD actions (create, update, close, merge, review), enabling Port Workflows to manage GitHub pull requests with full lifecycle support
- Added issue actions (create, edit, close), enabling Port Workflows to create, update, and close GitHub issues with labels and assignee support


## 6.13.6 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 6.13.5 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 6.13.4 (2026-09-15)


### Bug Fixes

- Treat empty Port mapping as a valid no-op during resync so the integration stays alive, marks resync as completed, and actions continue to work.


## 6.13.3 (2026-09-14)


### Improvements

- Expose GitHub workflow conclusion on workflow node run output when dispatch_workflow completes, so downstream workflow JQ can reference it


## 6.13.2 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 6.13.1 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 6.13.0 (2026-09-09)


### Features

- Add a dedicated `mcp` kind to discover MCP servers from `mcp.json`/`.mcp.json` files bundled with agent plugins, emitting one entity per server with derived transport (http/stdio) and full create/update/delete parity on live push events.


## 6.12.1 (2026-09-09)


### Bug Fixes

- Restore live-event deletes for file-kind itemsToParse item removals, whole-file deletes, and renames. Modified files with itemsToParse emit old content as deletes and new content as upserts; DSP keeps entities that appear in both lists.


## 6.12.0 (2026-09-08)


### Features

- Add GitHub permission probing for PAT and GitHub App authentication


## 6.11.1 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 6.11.0 (2026-09-07)


### Improvements

- Added run logs and status labels to the dispatch_workflow action, so Port shows when a workflow is being dispatched, running, or finished with its GitHub conclusion. Dispatch failures now report GitHub's error message even when the response body is not JSON


## 6.10.17 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 6.10.16 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 6.10.15 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 6.10.14 (2026-09-03)


### Bug Fixes

- Fixed multi-document YAML parsing in the GitHub file exporter


## 6.10.13 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 6.10.12 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 6.10.11 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 6.10.10 (2026-09-01)


### Improvements

- Rename debug.py to debug_resync.py and add debug_probe.py for local probe runs


## 6.10.9 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 6.10.8 (2026-08-31)


### Features

- Expanded SAML email enrichment to support enterprise-level SAML SSO by automatically falling back to the enterprise identity provider when org-level SAML is not configured, enabling __SAMLEmail population for customers who centralize SAML at the enterprise level. Requires a classic PAT from an enterprise owner with read:enterprise scope.


## 6.10.7 (2026-08-31)


### Improvements

- Expanded pull request live events to support all webhook actions and added pull request review live events with automatic webhook configuration updates


## 6.10.6 (2026-08-31)


### Features

- Expanded user email enrichment by adding includeVerifiedDomainEmails selector, enabling customers on GitHub Enterprise Cloud with verified domains to include organizationVerifiedDomainEmails on exported users. No N+1 API calls; the field is inlined into the existing member list query.


## 6.10.5 (2026-08-31)


### Bug Fixes

- Added retry with exponential backoff for GraphQL errors during team member enrichment. GitHub server-side errors like "Something went wrong while executing your query" are retried up to 3 times before failing, preventing a single error from aborting the entire team resync.


## 6.10.4 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 6.10.3 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 6.10.2 (2026-08-28)


### Bug Fixes

- Fixed user sync abort when SAML identity query returns FORBIDDEN by handling GraphQLForbiddenFieldError gracefully, restoring pre-6.9.6 behavior of continuing with empty SAML map


## 6.10.1 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 6.10.0 (2026-08-26)


### Features

- Add an `excludeArchived` selector to skip archived repositories during repository discovery for pull request, issue, workflow, release, file, folder, skill, and other per-repository kinds.


## 6.9.7 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 6.9.6 (2026-08-26)


### Bug Fixes

- Fix: Retry GraphQL queries without forbidden fields when field-level permission errors occur


## 6.9.5 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 6.9.4 (2026-08-24)


### Features

- Add bulk update and bulk delete actions for GitHub external custom property values APIs, with automatic 100-repo batching and multi-org support.


## 6.9.3 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 6.9.2 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 6.9.1 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 6.9.0 (2026-08-23)


### Features

- Added a `package` kind that ingests GitHub Container Registry (GHCR) packages.


## 6.8.2 (2026-08-23)


### Improvements

- Log an error when GitHub webhook signature verification fails


## 6.8.1 (2026-08-19)


### Bug Fixes

- Allow empty files in GraphQL resync to align with REST/webhook paths


## 6.8.0 (2026-08-19)


### Features

- Added the git blob SHA (`blob_sha`) of each `SKILL.md` file to the `skill` kind's raw payload, enabling content-addressed duplicate/change detection without diffing full file text.


## 6.7.29 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 6.7.28 (2026-08-18)


### Bug Fixes

- Fix stale repository data on live events by bypassing cached repository metadata when processing repository webhooks.


## 6.7.27 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 6.7.26 (2026-08-17)


### Improvements

- Add missing Field titles and descriptions required by PortAppConfig schema validation.


## 6.7.25 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 6.7.24 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 6.7.23 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 6.7.22 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 6.7.21 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 6.7.20 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 6.7.19 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 6.7.18 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 6.7.17 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 6.7.16 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 6.7.15 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 6.7.14 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 6.7.13 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 6.7.12 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 6.7.11 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 6.7.10 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 6.7.9 (2026-08-03)


### Improvements

- Add a default value override for authentication mode


## 6.7.8 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 6.7.7 (2026-07-30)


### Improvements

- Github form displays either PAT or App fields and marks them as required


## 6.7.6 (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 6.7.5 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 6.7.4 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 6.7.3 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 6.7.2 (2026-07-28)


### Improvements

- Omit unset repository filters from default Skill path schema entries.


## 6.7.1 (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 6.7.0 (2026-07-27)


### Features

- Added `skill` kind to discover Agent Skills (`SKILL.md`) via glob paths
  (defaults: `.agents/skills/**/SKILL.md`, `.agent/skills/**/SKILL.md`,
  `.cursor/skills/**/SKILL.md`, `.claude/skills/**/SKILL.md`,
  `.codex/skills/**/SKILL.md`, `.github/skills/**/SKILL.md`,
  `.opencode/skills/**/SKILL.md`, `skills/**/SKILL.md`) with multi-org
  path selectors (same shape as the file kind)
- Added `plugin` kind to detect agent plugin packages (aligned with
  [obra/superpowers](https://github.com/obra/superpowers)): `.claude-plugin/`,
  `.cursor-plugin/`, `.codex-plugin/`, `.agents/plugins/`, `.kimi-plugin/`,
  `.opencode/plugins/`, `.pi/extensions/`, `gemini-extension.json`, with
  multi-org path selectors


## 6.6.3 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 6.6.2 (2026-07-27)


### Features

- Expanded team payload by fetching the external IdP group linked to each team via the GitHub EMU external groups API, enabling customers to relate `githubTeam` entities to Entra ID groups ingested from the Entra ID Ocean integration. Controlled by the new `include_external_group` selector field (default: `false`).


## 6.6.1 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 6.6.0 (2026-07-26)


### Features

- Added incremental sync for `repository`, `issue`, `pull-request`, `workflow-run`, `release`, `deployment`, `dependabot-alert`, and `code-scanning-alert`, so scheduled resyncs fetch only changes since the last cursor. Workflow runs filter on GitHub's `created` parameter only, so a run created before the cursor that finishes afterward may keep a stale `status`/`conclusion` until the next full sync. Releases and deployments intentionally use `created_at` for the cutoff because those resources are immutable


## 6.5.2 (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 6.5.1 (2026-07-23)


### Bug Fixes

- Re-apply spec changes


## 6.5.0 (2026-07-23)


### Improvements

- Updated GitHub client creation to use authenticator-scoped `create_github_client()` for resyncs and `create_github_client_for_org()` for webhook and action requests.
- Resync handlers iterate `get_auth_provider().list_authenticators()` and discover organizations via `RestOrganizationExporter.get_paginated_resources()`.
- Removed `GitHubAuthenticatorFactory` and the sync legacy client factory path.
- Removed deprecated `OrganizationLoginAndTypeGenerator`; file and folder pattern builders call `RestOrganizationExporter.get_paginated_resources()` directly.
- Deprecated `githubAppInstallationId`; GitHub App organization scope is discovered from app installations. OAuth installations no longer publish `githubAppInstallationId` or `githubOrganization`, so `githubOrganization` remains editable in the integration config.


## 6.4.2 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 6.4.1 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 6.4.0 (2026-07-22)


### Features

- Added an `includeVariables` selector option for the `environment` kind that fetches environment variables (via the paginated GitHub variables REST API) and exposes them as `__variables` on each environment. (#3591)


## 6.3.8 (2026-07-22)


### Improvements

- Implement fetching excluded fields individually as well as property-reduction for unknown 200 errors.


## 6.3.7 (2026-07-22)


### Improvements

- Use shared Ocean relative time helpers for pull request and workflow run lookback selectors.


## 6.3.6 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 6.3.5 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 6.3.4 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 6.3.3 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 6.3.2 (2026-07-21)


### Improvements

- Upgraded integration dependencies (#1)


## 6.3.1 (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 6.3.0 (2026-07-20)


### Improvements

- Restructured GitHub App authentication internals behind installation-scoped backends and a central installation registry. No user-facing behavior change.
- Set GitHub App JWT `iat` 60 seconds in the past to tolerate clock drift between Ocean and GitHub.
- Refreshed the GitHub App installation registry on a 15-minute TTL.


## 6.2.25 (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


## 6.2.24 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.3


## 6.2.23 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.2


## 6.2.22 (2026-07-17)


### Features

- Expanded team member ingestion to support GitHub Enterprise (`ent:*`) teams by falling back to the REST members API when GraphQL returns null, enabling Port to display members for EMU organisations.


## 6.2.21 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.1


## 6.2.20 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.45.0


## 6.2.19 (2026-07-15)


### Improvements

- Recover from GraphQL queries that return HTTP 200 with unknown errors by shrinking the page size and retrying until the page succeeds


## 6.2.18 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.44.14


## 6.2.17 (2026-07-15)


### Improvements

- Properly handle GraphQL rate-limit responses with bounded retry logic (max 5 attempts) and sleep-until-reset backoff
- Detect both primary rate limits (HTTP 200 with exhausted x-ratelimit-* headers) and secondary rate limits (retry-after header)


## 6.2.16 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.13


## 6.2.15 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.12


## 6.2.14 (2026-07-13)


### Improvements

- Implement property-reduction optimization for expensive GraphQL paginated requests


## 6.2.13 (2026-07-13)


### Improvements

- Bumped ocean version to ^0.44.11


## 6.2.12 (2026-07-12)


### Improvements

- Renamed the `update_repo_external_properties` action to `update_repo_external_custom_properties` and updated it to use GitHub's `/properties/installations/values` API endpoint.


### Bug Fixes

- Handle non-JSON GitHub API error responses when updating external custom properties.


## 6.2.11 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.10


## 6.2.10 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.9


## 6.2.9 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.8


## 6.2.8 (2026-07-12)


### Improvements

- Added `legacyDispatchWorkflowTracking` configuration for GitHub Enterprise Server versions older than 3.21 that do not support `return_run_details` on workflow dispatch. When enabled, the dispatch_workflow action polls GitHub for workflow runs and serializes dispatches per organization/repository/workflow.


## 6.2.7 (2026-07-10)


### Bug Fixes

- Reverted the file-kind live event deletion changes introduced in 6.2.3 that fetched old file content for `items_to_parse` deletions.


## 6.2.6 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.7


## 6.2.5 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.6


## 6.2.4 (2026-07-07)


### Improvements

- Use GitHub workflow run ID returned on dispatch to track workflow runs, enabling concurrent dispatch workflow action executions.


## 6.2.3 (2026-07-02)


### Bug Fixes

- Fixed file-kind live events not deleting entities when a file is deleted or renamed, or an item is removed from a file that uses `items_to_parse`. When `items_to_parse` is configured, old content is fetched from the before commit (concurrently with new content) so the delete path carries real content. When `items_to_parse` is not configured, deletions for removed and renamed files are emitted from metadata only, avoiding extra Contents API calls.


## 6.2.2 (2026-07-02)


### Improvements

- Improve log message in the GraphQL error handler


## 6.2.1 (2026-07-02)


### Improvements

- Bumped ocean version to ^0.44.5


## 6.2.0 (2026-07-01)


### Features

- Added `update_repo_external_properties` action that pushes Port blueprint property values to GitHub repository external properties.


## 6.1.3 (2026-06-30)


### Improvements

- Bumped ocean version to ^0.44.4


## 6.1.2 (2026-06-29)


### Improvements

- Added an opt-in `enrichWithFirstCommit` flag to the `deployment` kind that attaches the earliest commit since the previous deployment under `__firstCommit`, powering the DORA Lead Time for Changes metric (defaults to false; adds one API call per deployment when enabled).


## 6.1.1 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.3


## 6.1.0 (2026-06-28)


### Improvements

- Added integration tests for all kinds of resources


## 6.0.14 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.2


## 6.0.13 (2026-06-25)


### Bug Fixes

- Implemented rate limit reservation threshold to prevent resync deadlocks


## 6.0.12 (2026-06-25)


### Improvements

- Reduce GraphQL API minimum page size to 1, add tests to formalize page-recovery behavior


## 6.0.11 (2026-06-25)


### Improvements

- Bumped ocean version to ^0.44.1


## 6.0.10 (2026-06-25)


### Improvements

- Added a warning log when a GraphQL query's page size is reduced on retry


## 6.0.9 (2026-06-25)


### Improvements

- All Pydantic imports modified to v1 in order to allow for gradual migration to v2


## 6.0.8 (2026-06-23)


### Bug Fixes

- Fix semaphore permit leak in `GitHubRateLimiter.__aenter__` on cancellation


## 6.0.7 (2026-06-22)


### Improvements

- Retry timed-out Graphql paginated requests with lower page size.


## 6.0.6 (2026-06-22)


### Improvements

- Bumped ocean version to ^0.43.19


## 6.0.5 (2026-06-18)


### Features

- Added a `closedSinceDate` pull request selector to ingest all closed PRs since an absolute date.


## 6.0.4 (2026-06-18)


### Bug Fixes

- Fixed pull request resync stopping when only some repositories failed during parallel fetch; remaining repository pages are processed, failures are logged, and all errors are reported together when the resync completes


## 6.0.3 (2026-06-15)


### Improvements

- Bumped ocean version to ^0.43.18


## 6.0.2 (2026-06-14)


### Improvements

- Add happy flow integration test


## 6.0.1 (2026-06-11)


### Improvements

- Bumped ocean version to ^0.43.17


## 6.0.0 (2026-06-10)


### Improvements

- Parse yaml files in the file kind with yaml spec 1.2 by default


## 5.5.33 (2026-06-09)


### Improvements

- Added `statuses` selector to `workflow-run` kind to filter runs by status or conclusion. Accepts a list of values; each additional status results in one extra API call per workflow.
- Added `since` selector to `workflow-run` kind to limit resync to runs created within the last N days.
- Added `sinceDate` selector to `workflow-run` kind to limit resync to runs created on or after a fixed ISO 8601 date. Ignored if `since` is also set.


## 5.5.32 (2026-06-09)


### Bug Fixes

- Fixed `workflow-run` webhook processor to treat `completed` events as upserts instead of deletions.


## 5.5.31 (2026-06-09)


### Improvements

- Bumped ocean version to ^0.43.16


## 5.5.30 (2026-06-08)


### Improvements

- Add reviews and statusCheckRollup to returned pull request kind in GraphQL-based exporter


## 5.5.29 (2026-06-08)


### Bug Fixes

- Fixed sync failures from intermittent 500 errors on large pages by retrying with a smaller page size


## 5.5.28 (2026-06-07)


### Improvements

- Bumped ocean version to ^0.43.15


## 5.5.27 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.14


## 5.5.26 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.13


## 5.5.25 (2026-06-03)


### Improvements

- Bumped version to 5.5.25


## 5.5.23 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.12


## 5.5.22 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.11


## 5.5.21 (2026-06-01)


### Improvements

- Bumped ocean version to ^0.43.10


## 5.5.20 (2026-05-31)


### Bug Fixes

- Fixed asyncio event loop error when `repoManagedMapping` is enabled with multiple file resources.


## 5.5.19 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.9


## 5.5.18 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.8


## 5.5.17 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.7


## 5.5.16 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.6


## 5.5.15 (2026-05-29)


### Improvements

- Bumped ocean version to ^0.43.4


## 5.5.14 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.3


## 5.5.13 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.2


## 5.5.12 (2026-05-27)


### Bug Fixes

- Fixed OOM crashes during repository enrichment by sub-batching calls to process at most 10 repositories concurrently and preventing cache pollution from enriched data


## 5.5.11 (2026-05-27)


### Improvements

- Point `repoSearch` selector description to Port docs limitations instead of duplicating GitHub Search API constraints in the UI.


## 5.5.10 (2026-05-26)


### Improvements

- Bumped ocean version to ^0.43.1


## 5.5.9 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.43.0


## 5.5.8 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.11


## 5.5.7 (2026-05-25)


### Improvements

- Applied independent resync streaming to pull request syncs so one failed stream does not block the remaining streams, while still surfacing deferred errors to prevent unsafe reconciliation deletes.


## 5.5.6 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.10


## 5.5.5 (2026-05-24)


### Improvements

- Bumped ocean version to ^0.42.9


## 5.5.4 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.8


## 5.5.3 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.7


## 5.5.2 (2026-05-20)


### Improvements

- Added optional GitHub Pages enrichment for repository resources via the `pages` included relation, storing the Pages configuration under `__pages`.


## 5.5.1 (2026-05-20)


### Improvements

- Added `labeled` and `unlabeled` to the supported `pull_request` webhook actions so PR label changes are processed in real time.


## 5.5.0 (2026-05-19)


### Bug Fixes

- Added `excludeGraphqlFields` selector for PR GraphQL queries to omit problematic fields (e.g. `additions`, `deletions`, `changedFiles`) as a workaround for GitHub GraphQL query failures.


## 5.4.16 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.6


## 5.4.15 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.5


## 5.4.14 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.4


## 5.4.13 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.3


## 5.4.12 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.2


## 5.4.11 (2026-05-17)


### Bug Fixes

- Fixed workflow push webhook processing to detect removed workflow files and propagate workflow deletions.


## 5.4.10 (2026-05-14)


### Bug Fixes

- Prevent team resync from crashing when GraphQL returns `organization.team` as null for enterprise teams; log and skip the team instead.


## 5.4.9 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.1


## 5.4.8 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.0


## 5.4.7 (2026-05-13)


### Improvements

- Bumped ocean version to ^0.41.9


## 5.4.6 (2026-05-13)


### Improvements

- Cached recursive git tree retrieval in file exporter to reduce repeated API calls per repo/branch during file matching.


## 5.4.5 (2026-05-12)


### Bug Fixes

- Prevented resync failures when `includedFiles` targets a path that is not a regular file (e.g. symlink/submodule) or when the GitHub Contents API response is missing `content`/`encoding`.


## 5.4.4 (2026-05-12)


### Improvements

- Bumped ocean version to ^0.41.8


## 5.4.3 (2026-05-12)


### Bug Fixes

- Added opt-in `customProperties` selector under `includedRelations` to enrich repositories with organization custom property values via the properties/values API.


## 5.4.2 (2026-05-11)


### Bug Fixes

- Fix repo search query in live-events


## 5.4.1 (2026-05-10)


### Improvements

- Enriched GitHub team export and team webhook upsert payloads with organization context, and consolidated GraphQL team-member enrichment.


## 5.4.0 (2026-05-07)


### Improvements

- Added `skipWebhookPatching` configuration option to prevent the integration from patching existing webhook configurations


## 5.3.20 (2026-05-07)


### Improvements

- Bumped ocean version to ^0.41.7


## 5.3.19 (2026-05-06)


### Bug Fixes

- Fixed `RequestNotRead` error during branch resync retries caused by `before_retry_async` accessing `request.content` on an unread streaming body. httpx does not pre-buffer the body for bodyless GET requests, so `request.content` raised `httpx.RequestNotRead` on retry. Replaced with `request.read()` which materialises the stream safely regardless of body type.


## 5.3.18 (2026-04-30)


### Improvements

- Bumped ocean version to ^0.41.6


## 5.3.17 (2026-04-29)


### Bug Fixes

- Removed unused `PageInfoFields` GraphQL fragment from the single pull request detail query, which caused all webhook-triggered PR updates to fail when using `api: graphql`


## 5.3.16 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 5.3.15 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 5.3.14 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.4


## 5.3.13 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.3


## 5.3.12 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.2


## 5.3.11 (2026-04-21)


### Bug Fixes

- Removed `extra = "forbid"` from the GitHub user and team selector blocks


## 5.3.10 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.1


## 5.3.9 (2026-04-20)


### Improvements

- Bumped ocean version to ^0.41.0


## 5.3.8 (2026-04-20)


### Improvements

- Added `includeSAMLEmail` selector to enrich exported users and team members with `__SAMLEmail` from the org SAML identity provider, and propagated the option through resync and webhook flows.


## 5.3.7 (2026-04-20)


### Improvements

- Added further context to dispatch event evaluation logs
- Revised include_relations selector's title and description


## 5.3.6 (2026-04-16)


### Improvements

- Added structured repository relations enrichment configuration (teams/sbom/collaborators), including collaborator `affiliation` support.
- Expanded repository webhook handling to also react to collaborator/team collaborator events so repository entities can be re-enriched when relationships change.


## 5.3.5 (2026-04-16)


### Improvements

- Bumped ocean version to ^0.40.7


## 5.3.4 (2026-04-15)


### Improvements

- Bumped ocean version to ^0.40.6


## 5.3.3 (2026-04-15)


### Improvements

- Ignore enrich_with_first_commit if the api selector is set to rest instead of throwing ValidationError


## 5.3.2 (2026-04-14)


### Improvements

- changed log level to debug


## 5.3.1 (2026-04-14)


### Improvements

- Added warning log for unprocessed dispatch workflow run events due to actor mismatch


## 5.3.0 (2026-04-12)


### Improvements

- Added optional enrich with first commit selector for PR kind for LTTM metrics


## 5.2.19 (2026-04-12)


### Improvements

- Bumped ocean version to ^0.40.5


## 5.2.18 (2026-04-09)


### Improvements

- Add `selector.affiliation` support for the Collaborator kind (`all`/`direct`/`outside`).
- Skip Collaborator live events when `selector.affiliation` is not `all` to avoid catalog


## 5.2.17 (2026-04-09)


### Improvements

- Bumped ocean version to ^0.40.4


## 5.2.16 (2026-04-08)


### Improvements

- Bumped ocean version to ^0.40.3


## 5.2.15 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.2


## 5.2.14 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.1


## 5.2.13 (2026-04-06)


### Bug Fixes

- Fixed spacing for file kind's descriptions


## 5.2.12 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.0


## 5.2.11 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.39.1


## 5.2.10 (2026-04-05)


### Improvements

- Make github CI and gitlab CI docs more specific


## 5.2.9 (2026-04-05)


### Bug Fixes

- Fixed installation docs


## 5.2.8 (2026-04-05)


### Improvements

- Bumped ocean version to ^0.39.0


## 5.2.7 (2026-03-31)


### Bug Fixes

- Increased retries count in fetching dispatched workflow run and revised created filter to be more accurate


## 5.2.6 (2026-03-30)


### Improvements

- Enabled formMappingEnabled flag


## 5.2.5 (2026-03-30)


### Improvements

- Bumped ocean version to ^0.38.27


## 5.2.4 (2026-03-29)


### Improvements

- Updated description for attached files


## 5.2.3 (2026-03-25)


### Improvements

- Add static resource examples to the integration, enabling blueprint mapping before any data has been ingested.


## 5.2.2 (2026-03-25)


### Improvements

- Bumped ocean version to ^0.38.24


## 5.2.1 (2026-03-24)


### Improvements

- Renamed the pull request `since` selector label from "Since (Days)" to "Closed PRs Lookback Days" and updated its description to clarify it applies to the lookback window for closed pull requests.


## 5.2.0 (2026-03-24)


### Improvements

- Renamed `included files` to `Additional files`


## 5.1.36 (2026-03-24)


### Improvements

- Bumped ocean version to ^0.38.23


## 5.1.35 (2026-03-22)


### Bug Fixes

- Fixed `team` collaborator webhook processing by iterating REST team-members pagination correctly and mapping REST payload fields.
- Standardized collaborator webhook enrichment to avoid emitting multiple repository-enriched data in webhook upserts/deletes.


## 5.1.34 (2026-03-22)


### Improvements

- Refined selectors descriptions


## 5.1.33 (2026-03-22)


### Improvements

- Bumped ocean version to ^0.38.22


## 5.1.32 (2026-03-19)


### Improvements

- Bumped ocean version to ^0.38.21


## 5.1.31 (2026-03-17)


### Improvements

- Pre-compute `__is_default_branch` on branch entities during hydration to avoid expensive JQ comparisons at scale


## 5.1.30 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.20


## 5.1.29 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.19


## 5.1.28 (2026-03-16)


### Improvements

- Use port_ocean for included_files repo_branch_matches and resolve_included_file_path


## 5.1.27 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.18


## 5.1.26 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.17


## 5.1.25 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.16


## 5.1.24 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.14


## 5.1.23 (2026-03-13)


### Bug Fixes

- Configured HTTP client to follow redirects by default to handle renamed or moved GitHub repositories


## 5.1.22 (2026-03-12)


### Bug Fixes

- Updated base client GraphQL error filtering to ignore errors with type "NOT_FOUND" by default


## 5.1.21 (2026-03-12)


### Improvements

- Bumped ocean version to ^0.38.12
- Updated `_search` method signature to accept `field` to align with the base `JQEntityProcessor` interface


## 5.1.20 (2026-03-11)


### Improvements

- Enrich team members with their SAML identity email when available


## 5.1.19 (2026-03-11)


### Improvements

- Bumped ocean version to ^0.38.11


## 5.1.18 (2026-03-10)


### Improvements

- Bumped ocean version to ^0.38.10


## 5.1.17 (2026-03-09)


### Improvements

- Bumped ocean version to ^0.38.9


## 5.1.16 (2026-03-08)


### Bug Fixes

- Removed the `includeBots` selector from user sync and always use the standard org members GraphQL query.


## 5.1.15 (2026-03-08)


### Improvements

- Bumped ocean version to ^0.38.7


## 5.1.14 (2026-03-04)


### Bug Fixes

- Removed the `is_personal_org` check when fetching the GitHub App installation ID


## 5.1.13 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.6


## 5.1.12 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.5


## 5.1.11 (2026-03-02)


### Improvements

- Bumped ocean version to ^0.38.4


## 5.1.10 (2026-03-02)


### Bug Fixes

- Fixed pull-request selector in default mapping to use correct field name `states` instead of `state`


## 5.1.9 (2026-03-02)


### Bug Fixes

- Handle repository visibility transitions in `repository` webhooks by emitting delete events when a repository no longer matches the configured visibility filter.


## 5.1.8 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.3


## 5.1.7 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.2


## 5.1.6 (2026-02-27)


### Improvements

- Added logs for visibility in the pull request exporter


## 5.1.5 (2026-02-27)


### Bug Fixes

- Fixed graphql pull request exporter to include merged pull requests


## 5.1.4 (2026-02-27)


### Improvements

- Added support for additional retryable methods to support transient GitHub API errors retry for graphql requests


## 5.1.3 (2026-02-26)


### Improvements

- Refactored `GitHubRateLimiter` to eliminate race conditions by ensuring rate limit state is initialised from the first response per window and maintained via an optimistic internal counter, removing the need to read response headers on every call.
- Added `retry-after` header support so 429 responses without standard `x-ratelimit-*` headers are handled correctly.
- Rate limit state resets automatically on epoch expiry or after sleeping through an exhausted window, ensuring a fresh server read at the start of each new window.


## 5.1.2 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.1


## 5.1.1 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.0


## 5.1.0 (2026-02-26)


### Features

- Added `deployment-status` kind to track GitHub deployment statuses with full resync and real-time webhook support. Includes task and environment filters via selector configuration.


## 5.0.48 (2026-02-25)


### Improvements

- Restored REST API page size to 100.


## 5.0.47 (2026-02-25)


### Improvements

- Reduced REST API page size from 100 to 50 to lower rate limit pressure
- Set retry base delay to 1 second for GitHub to prevent wasted 0s retry attempts
- Added info-level logging across retry transport, GitHub client, and rate limiter for full request lifecycle traceability


## 5.0.46 (2026-02-25)


### Improvements

- Added structured rate limit logging on retry for easier debugging.


## 5.0.45 (2026-02-25)


### Bug Fixes

- Replace null control characters with "[null]" string


## 5.0.44 (2026-02-25)


### Improvements

- Bumped ocean version to ^0.37.3


## 5.0.43 (2026-02-24)


### Improvements

- Improved `includedFiles` enrichment for GitHub repository/folder/file kinds by introducing a reusable enrichment module, adding batch fetch caching/in-flight deduplication, and expanding test coverage.

- Improved `includedFiles` path resolution for monorepos to resolve relative to each matched folder/file (and avoid accidental double-joining of base paths).


## 5.0.42 (2026-02-24)


### Improvements

- Bumped ocean version to ^0.37.2


## 5.0.41 (2026-02-24)


### Improvements

- PortAppConfig model strict kinds enforcements


## 5.0.40 (2026-02-23)


### Bug Fixes

- Fixed crash when GitHub GraphQL API returns null file data during file resync (e.g. binary files, large files, or files deleted between listing and content fetch)


## 5.0.39 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.1


## 5.0.38 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.0


## 5.0.37 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.36.0


## 5.0.36 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.35.8


## 5.0.35 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.7


## 5.0.34 (2026-02-15)


### Features

- Added support for workflow node runs in the dispatch workflow: the executor and webhook processor now handle both action runs and workflow node runs via the unified run API.


## 5.0.33 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.6


## 5.0.32 (2026-02-12)


### Bug Fixes

- Fixed dispatch workflow action - object inputs are now parsed to string


## 5.0.31 (2026-02-12)


### Improvements

- Bumped ocean version to ^0.35.5


## 5.0.30 (2026-02-11)


### Features

- Added `includedFiles` selector for repository, folder and file entities to fetch file contents (e.g. README.md, CODEOWNERS) during enrichment and expose them under `__includedFiles` in the raw data
- Added deprecation warning when using `file://` prefix in mappings, guiding users to migrate to the new `includedFiles` selector


## 5.0.29 (2026-02-11)


### Improvements

- Improved batch processing to process tasks concurrently as repositories are fetched, optimizing resource utilization and reducing overall processing time.


## 5.0.28 (2026-02-10)


### Bug Fixes

- Fixed empty responses not being properly handled in GitHub exporters for webhooks by returning None instead of empty objects, with updated type hints to allow None values when no item is returned.


## 5.0.27 (2026-02-09)


### Bug Fixes

- Fixed GitHub webhook delete handling by enriching `deleted_raw_results` with repository + organization metadata across processors (branch, tag, collaborator, issue, pull request, release, workflow run).
- Enriched workflow run exporter responses with repository + organization metadata for consistent mappings.


## 5.0.26 (2026-02-09)


### Bug Fixes

- Include `__typename` in the pull-request GraphQL query for `reviewRequests.requestedReviewer` to support reviewer type extraction.


## 5.0.25 (2026-02-06)


### Bug Fixes

- Retry transient GitHub 500 errors across GitHub API requests, and include the GitHub request id in error logs for correlation.


## 5.0.24 (2026-02-05)


### Improvements

- Log warnings when GitHub API rate limits are exhausted or near exhaustion (keep other quota logs at debug).


## 5.0.23 (2026-02-05)


### Features

- Added `defaultBranchOnly` selector for branch ingestion to sync only the repository default branch (takes precedence over `branchNames`) across resync and live-events.


## 5.0.22 (2026-02-03)


### Bug Fixes

- Fixed repository-webhook upsertion for GitHub App authentication by correctly iterating the `GET /installation/repositories` response shape.

### Improvements

- Improved webhook creation logs to include whether the target is an organization or repository.


## 5.0.21 (2026-02-02)


### Improvements

- Updated embedded installation/docs links in `.port/spec.yaml` to point to the new GitHub Ocean docs routes.


## 5.0.20 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.4


## 5.0.19 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.3


## 5.0.18 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.1


## 5.0.17 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.0


## 5.0.16 (2026-01-29)


### Improvements

- Bumped ocean version to ^0.34.0


## 5.0.15 (2026-01-28)


### Bug Fixes

- Fix cache misses on repository kind when relationships are included.


## 5.0.14 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.1


## 5.0.13 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.0


## 5.0.12 (2026-01-26)


### Improvements

- Bumped ocean version to ^0.32.17


## 5.0.11 (2026-01-22)


### Bug Fixes

- Retried GitHub rate-limit `403` responses when rate-limit headers indicate an exhausted quota, and increased backoff window to better align with reset timings.


## 5.0.10 (2026-01-22)


### Improvements

- Fix SAML identity provider timeout for large organizations
- Added prevention of multi client created for multiple requests


## 5.0.9 (2026-01-22)


### Improvements

- Bumped ocean version to ^0.32.16


## 5.0.8 (2026-01-21)


### Improvements

- Bumped ocean version to ^0.32.15


## 5.0.7 (2026-01-20)


### Improvements

- Bumped ocean version to ^0.32.14


## 5.0.6 (2026-01-18)


### Improvements

- Standardized concurrency control on branch resync handler by applying repository-level task batching.
- Improved async task orchestration on branch kind to prevent unbounded fan-out while preserving streaming behavior.
- Added `branchNames` selector to explicitly target specific branches during resync, bypassing full branch pagination for faster, lower-API-cost runs on large repositories/branches.


## 5.0.5 (2026-01-18)


### Improvements

- Removed limitation on number of PRs and number of days back for fetching pull requests.


## 5.0.4 (2026-01-16)


### Improvements

- Bumped ocean version to ^0.32.13


## 5.0.3 (2026-01-15)


### Improvements

- Bumped ocean version to ^0.32.12


## 5.0.2 (2026-01-14)


### Improvements

- Changed integration's data source card's title in catalog


## 5.0.1 (2026-01-14)


### Improvements

- Bumped ocean version to ^0.32.11


## 5.0.0 (2026-01-14)


### Improvements

- mark integration version GA


## 4.7.4-beta (2026-01-14)


### Improvements

- Added `databaseId` to team GraphQL fields.
- Refactored the team members listing query to reuse the `TeamFields` fragment.


## 4.7.3-beta (2026-01-14)


### Improvements

- Added embedded installation docs to spec.yaml for supported installation methods


## 4.7.2-beta (2026-01-14)


### Improvements

- Allow using branch ref from inputs upon dispatch workflow action trigger


## 4.7.1-beta (2026-01-11)


### Improvements

- Bumped ocean version to ^0.32.10


## 4.7.0-beta (2026-01-05)


### Features

- Added support for creating webhooks for personal accounts by subscribing at the repository level for owned repositories.


## 4.6.0-beta (2026-01-05)


### Features

- Added support for repo-managed Port app config for the GitHub Ocean integration, loading mapping from `.github-private/port-app-config.yml` and triggering a resync on config changes.


## 4.5.6-beta (2025-12-30)


### Bug Fixes

- Fixed branch resync failures when branch names contain special characters by properly URL-encoding branch names before inserting them into API endpoint URLs.


## 4.5.5-beta (2025-12-24)


### Improvements

- Bumped ocean version to ^0.32.9


## 4.5.4-beta (2025-12-23)


### Improvements

- Bumped ocean version to ^0.32.8


## 4.5.3-beta (2025-12-22)


### Improvements

- Bumped ocean version to ^0.32.7


## 4.5.2-beta (2025-12-18)


### Improvements

- Bumped ocean version to ^0.32.5


## 4.5.1-beta (2025-12-18)


### Improvements

- Added codeowners property to repository blueprint with file:// mapping to sync CODEOWNERS file content from repositories


## 4.5.0-beta (2025-12-17)


### Features

- Dependency graph SBOM can now be returned in the repository by adding "sbom" to included relationships.


## 4.4.12-beta (2025-12-17)


### Features

- Added an optional GraphQL-based pull request exporter for GitHub that returns graphql data when `api` is set to `graphql`, while preserving existing REST behavior by default.
- Added a webhook ping processor to gracefully handle GitHub `ping` events without affecting stored entities.


## 4.4.11-beta (2025-12-17)


### Improvements

- Enriched branch and tag exporter and webhook processors responses with repository metadata, including the underlying repository object, to enable richer mappings and downstream processing.


## 4.4.10-beta (2025-12-17)


### Features

- Added severity selector for code scanning alert ingestion and webhooks
- Added severity and ecosystem selectors for dependabot alert ingestion and webhooks


## 4.4.9-beta (2025-12-17)


### Features

- Added task and environment selectors for deployment ingestion and webhooks


## 4.4.8-beta (2025-12-16)


### Features

- Added support for labels selector when ingesting issues, allowing filtering by label in the issues ingestion.


## 4.4.7-beta (2025-12-16)


### Improvements

- Bumped ocean version to ^0.32.4


## 4.4.6-beta (2025-12-15)


### Improvements

- Bumped ocean version to ^0.32.3


## 4.4.5-beta (2025-12-14)


### Improvements

- Bumped ocean version to ^0.32.2


## 4.4.4-beta (2025-12-10)


### Improvements

- Removed folder kind and codeowners from integration default


## 4.4.3-beta (2025-12-10)


### Improvements

- Bumped ocean version to ^0.32.1


## 4.4.2-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.32.0


## 4.4.1-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.7


## 4.4.0-beta (2025-12-08)


### Improvements

- Add webhook support to repo search


## 4.3.3-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.6


## 4.3.2-beta (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.4


## 4.3.1-beta (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.3


## 4.3.0-beta (2025-11-28)


### Improvements

- Added folder kind to integration default


## 4.2.0-beta (2025-11-17)


### Improvements

- Added support for ingesting CODEOWNERS files in the default mapping


## 4.1.16-beta (2025-12-07)


### Improvements

- Bumped ocean version to ^0.31.2


## 4.1.15-beta (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.1


## 4.1.14-beta (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.0


## 4.1.13-beta (2025-12-03)


### Improvements

- Bumped ocean version to ^0.30.7


## 4.1.12-beta (2025-12-01)


### Improvements

- Bumped ocean version to ^0.30.6


## 4.1.11-beta (2025-11-27)


### Improvements

- Bumped ocean version to ^0.30.5


## 4.1.10-beta (2025-11-26)


### Improvements

- Bumped ocean version to ^0.30.4


## 4.1.9-beta (2025-11-25)


### Improvements

- Bumped ocean version to ^0.30.3


## 4.1.8-beta (2025-11-24)


### Improvements

- Bumped ocean version to ^0.30.2


## 4.1.7-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.1


## 4.1.6-beta (2025-11-23)


### Improvements

- Change section to Git Providers in spec.yaml


## 4.1.5-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.0


## 4.1.4-beta (2025-11-23)


### Improvements

- Use GitHub Search API for repository export when authenticated as a GitHub App with Personal Account, falling back to list API otherwise.


## 4.1.3-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.29.10


## 4.1.2-beta (2025-11-20)


### Improvements

- Bumped ocean version to ^0.29.9


## 4.1.1-beta (2025-11-20)


### Improvements

- Adapt to the new ocean core itemstoparse logic


## 4.1.0-beta (2025-11-19)


### Bug Fixes

- Fixed GitHub App authentication by requiring installation ID as a configuration parameter instead of fetching it dynamically, improving reliability and reducing API calls


## 4.0.0-beta (2025-11-19)


### Improvements

- Optional syncing of the authenticated user's personal account as a pseudo-organization when `includeAuthenticatedUser` is enabled.
- Repository exporter now supports both Organization and User contexts by selecting the correct API and handling visibility/affiliation accordingly.
- Propagated organization type through repository selectors and options.
- Introduced helper to centralize repository option construction.
- During user resync, enrich the personal user with their primary email when needed.
- Improved HTTP client error messages to include the HTTP method for clearer diagnostics.


## 3.3.10-beta (2025-11-19)


### Improvements

- dispatch workflow action spec naming improvements


## 3.3.9-beta (2025-11-19)


### Improvements

- Bumped ocean version to ^0.29.8


## 3.3.8-beta (2025-11-18)


### Improvements

- Bumped ocean version to ^0.29.7


## 3.3.7-beta (2025-11-17)


### Improvements

- Bumped ocean version to ^0.29.6


## 3.3.6-beta (2025-11-16)


### Improvements

- Revise OAuth configuration spec


## 3.3.5-beta (2025-11-13)


### Improvements

- Enriched pull request export with organization context across REST exporter responses and batches.


## 3.3.4-beta (2025-11-12)


### Bug Fixes

- Authenticate throw app jwt token in auth context request


## 3.3.3-beta (2025-11-11)


### Bug Fixes

- Get actor for github installation that uses an app


## 3.3.2-beta (2025-11-11)


### Bug Fixes

- Fixed GraphQL base URL for GitHub Enterprise Server, ensuring compatibility with GHES.
- Skipped and added warning log when a repository is not found during file export.


## 3.3.1-beta (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.5


## 3.3.0-beta (2025-11-10)


### Improvements

- Allow file/folder selectors to target all repositories when `repos` is omitted (supports exact and glob patterns)
- Centralize repository metadata retrieval and reuse across exporters
- Use shared resolver for repo/branch selection with consistent branch fallback
- Update folder options shape to grouped per-repo entries


## 3.2.5-beta (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.4


## 3.2.4-beta (2025-11-09)


### Improvements

- Bumped starlette version to 0.49.3


## 3.2.3-beta (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.3


## 3.2.2-beta (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.2


## 3.2.1-beta (2025-11-06)


### Improvements

- Bumped ocean version to ^0.29.1


## 3.2.0-beta (2025-11-04)


### Improvements

- Added support for running github workflows as part of Port actions


## 3.1.2-beta (2025-11-04)


### Improvements

- Bumped ocean version to ^0.29.0


## 3.1.1-beta (2025-11-04)


### Improvements

- Update `repo_search` selector to use `repoSearch` alias for camelCase consistency.


## 3.1.0-beta (2025-11-03)


### Features

- Added support for ingesting repositories using Github search API


## 3.0.5-beta (2025-11-03)


### Features

- Added bot filtering option for GitHub user sync


## 3.0.4-beta (2025-11-02)


### Improvements

- Bumped ocean version to ^0.28.19


## 3.0.3-beta (2025-10-27)


### Improvements

- Bumped ocean version to ^0.28.18


## 3.0.2-beta (2025-10-26)


### Improvements

- Bumped ocean version to ^0.28.17


## 3.0.1-beta (2025-10-21)


### Improvements

- Bumped ocean version to ^0.28.16


## 3.0.0-beta (2025-10-20)


### Features

- Added multi-organization support for GitHub integration
- Updated all resync functions to iterate through multiple organizations
- Modified webhook processors to include organization context
- Updated exporters to support organization parameters
- Added `organization` as a new resource kind


## 2.0.3-beta (2025-10-20)


### Improvements

- Bumped ocean version to ^0.28.15


## 2.0.2-beta (2025-10-15)


### Bug Fixes

- Updated Closed Pull Request Tests with Mocked Datetime


## 2.0.1-beta (2025-10-15)


### Improvements

- Bumped ocean version to ^0.28.14


## 2.0.0-beta (2025-09-30)


### Improvements

- Bumped ocean version to ^0.28.12


## 1.5.9-beta (2025-09-28)


### Improvements

- Bumped ocean version to ^0.28.11


## 1.5.8-beta (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.9


## 1.5.7-beta (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.8


## 1.5.6-beta (2025-09-17)


### Improvements

- Fix token decoder from oauth-flow


## 1.5.5-beta (2025-09-17)


### Improvements

- Bumped ocean version to ^0.28.7


## 1.5.4-beta (2025-09-16)


### Improvements

- Bumped ocean version to ^0.28.5


## 1.5.3-beta (2025-09-10)


### Improvements

- Bumped ocean version to ^0.28.4


## 1.5.2-beta (2025-09-08)


### Improvements

- Added GitHub API rate limiting with concurrency control
- Implemented GitHubRateLimiter based on GitHub's rate limit headers
- Added separate rate limit tracking for Rest and GraphQL endpoints
- Added semaphore-based concurrency control (default: 10 concurrent requests)
- Integrated rate limiting into base client with configurable parameters
- Improved error handling to distinguish between rate limit and permission errors
- Added rate limit monitoring and comprehensive logging


## 1.5.1-beta (2025-09-08)


### Improvements

- Bumped ocean version to ^0.28.3


## 1.5.0-beta (2025-09-04)


### Features

- Added support for Secret Scanning Alerts with new kind `secret-scanning-alerts`
- New Secret Scanning Alert exporter and webhook processor for real-time alert monitoring
- Support for filtering Secret Scanning Alerts by state (open, resolved, all)
- Added `hide_secret` selector option to control whether sensitive secret content is exposed in alert data
- Comprehensive webhook event mapping for Secret Scanning Alerts: created, publicly_leaked, reopened, resolved, validated


## 1.4.2-beta (2025-08-28)


### Features

- Enhanced branch exporter functionality with improved branch data processing and export capabilities
- Improved branch webhook processor to handle branch-related events more efficiently


## 1.4.1-beta (2025-08-28)


### Improvements

- Bumped ocean version to ^0.28.2


## 1.4.0-beta (2025-08-27)


### Features

- Enhanced repository selector to support multiple relationship types simultaneously
- Changed `included_property` to `included_relationships` to allow specifying both "collaborators" and "teams" in a single configuration
- Improved repository enrichment logic to handle multiple relationships efficiently


## 1.3.6-beta (2025-08-27)


### Improvements

- Bumped ocean version to ^0.28.1


## 1.3.5-beta (2025-08-26)


### Improvements

- Bumped ocean version to ^0.28.0


## 1.3.4-beta (2025-08-25)


### Bug Fixes

- Improved test reliability by using fixture-based datetime mocking instead of inline patching
- Consolidated datetime mocking logic into reusable fixture


## 1.3.3-beta (2025-08-24)


### Improvements

- Bumped ocean version to ^0.27.10


## 1.3.2-beta (2025-08-20)


### Improvements

- Bumped ocean version to ^0.27.9


## 1.3.1-beta (2025-08-19)


### Improvements

- Include name in GraphQL response for User and Team Member Kind


## 1.3.0-beta (2025-08-18)


### Improvements

- Added maxResults and since config options to include closed PRs during export
- Added Batch limiting (max 100 closed PRs) to prevent performance issues
- Modified Webhook processor to update (not delete) closed PRs when maxResults flag is enabled


## 1.2.11-beta (2025-08-18)


### Improvements

- Bumped ocean version to ^0.27.8


## 1.2.10-beta (2025-08-17)


### Improvements

- Bumped ocean version to ^0.27.7


## 1.2.9-beta (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.6


## 1.2.8-beta (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.5


## 1.2.7-beta (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.3


## 1.2.6-beta (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.2


## 1.2.5-beta (2025-08-07)


### Improvements

- Bumped ocean version to ^0.27.1


## 1.2.4-beta (2025-08-06)


### Improvements

- Improved folder kind ingestion performance by using the GitHub Search API to efficiently retrieve repository information.


## 1.2.3-beta (2025-08-05)


### Improvements

- Bumped ocean version to ^0.27.0


## 1.2.2-beta (2025-08-04)


### Improvements

- Bumped ocean version to ^0.26.3


## 1.2.1-beta (2025-08-03)


### Improvements

- Bumped ocean version to ^0.26.2


## 1.2.0-beta (2025-07-28)


### Features

- Added File validation for pull requests with GitHub check run integration
- Enhanced pull request webhook processor to trigger validation on open/sync events


## 1.1.2-beta (2025-07-25)


### Improvements

- Added improvement for selecting collaborators and team relationships on repository kind


## 1.1.1-beta (2025-07-24)


### Improvements

- Properly handle empty repo errors when ingesting files
- Properly handle empty repo errors when ingesting folders


## 1.1.0-beta (2025-07-23)


### Features

- Added support for Collaborator resources to track repository collaborators
- Implemented Collaborator webhook processor for real-time updates


## 1.0.9-beta (2025-07-22)


### Improvements

- Made the `repos` field optional in the file selector configuration. When omitted, the file selector will apply to all repositories.


## 1.0.8-beta (2025-07-20)


### Improvements

- Bumped ocean version to ^0.26.1


## 1.0.7-beta (2025-07-16)


### Improvements

- Bumped ocean version to ^0.25.5


## 1.0.6-beta (2025-07-09)


### Improvements

- Gracefully handle permission error when fetching external identities fail
- Properly handle ignoring default errors in graphql client


## 1.0.5-beta (2025-07-09)


### Bug Fixes

- Fix default resources not getting created due to blueprint config error


## 1.0.4-beta (2025-07-08)


### Improvements

- Fix deleted raw results in file webhook processor and improved logging in repository visibility type


## 1.0.3-beta (2025-07-08)


### Bug Fixes

- Fix Bug on GraphQL Errors throwing a stack of errors instead of specific error messages


## 1.0.2-beta (2025-07-08)


### Improvements

- Temporally trim default resources to just repository and pull request


## 1.0.1-beta (2025-07-07)


### Improvements

- Bumped ocean version to ^0.25.0


## 1.0.0-beta (2025-07-04)


### Features

- Bumped integration from dev to beta release


## 0.5.2-dev (2025-07-03)


### Bug Fixes

- Fixed error handling for repositories with Advanced Security or Dependabot disabled
- Previously, 403 errors for disabled features would crash the integration
- Now gracefully ignores these errors and returns empty results
- Affects both code scanning alerts, Dependabot alerts exporters and webhook upsertion


## 0.5.1-dev (2025-07-02)


### Improvements

- Bumped ocean version to ^0.24.22


## 0.5.0-dev (2025-07-01)


### Features

- Added file exporter functionality with support for file content fetching and processing
- Implemented file webhook processor for real-time file change detection and processing
- Added file entity processor for dynamic file content retrieval in entity mappings
- Added support for file pattern matching with glob patterns and size-based routing (GraphQL vs REST)


## 0.4.0-dev (2025-06-26)


### Features

- Added support for Github folder kind


## 0.3.1-dev (2025-06-30)


### Improvements

- Bumped ocean version to ^0.24.21


## 0.3.0-dev (2025-06-26)


### Improvements

- Added dev suffix to version number


## 0.3.0-dev (2025-06-25)


### Features

- Added support for User kinds
- Added support for Team kinds


## 0.2.11 (2025-06-26)


### Improvements

- Bumped ocean version to ^0.24.20


## 0.2.10 (2025-06-25)


### Improvements

- Bumped ocean version to ^0.24.19


## 0.2.9 (2025-06-24)


### Improvements

- Bumped ocean version to ^0.24.18


## 0.2.8 (2025-06-23)


### Improvements

- Bumped ocean version to ^0.24.17


## 0.2.7 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.16


## 0.2.6 (2025-06-22)


### Improvements

- Upgraded integration requests dependency (#1)


## 0.2.5-dev (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.15


## 0.2.4-dev (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.2.3-dev (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.2.2-dev (2025-06-16)


### Improvements

- Bumped ocean version to ^0.24.11


## 0.2.1-dev (2025-06-15)


### Improvements

- Bumped ocean version to ^0.24.10


## 0.2.0-dev (2025-06-13)


### Features

- Added support for Github workflows
- Added support support for Github workflow runs
- Implemented webhook processors for Workflow runs and workflows for real-time updates


## 0.1.17-dev (2025-06-13)


### Features

- Added support for Dependabot alerts and Code Scanning alerts with state-based filtering
- Implemented Dependabot alert and Code Scanning alert webhook processor for real-time updates


## 0.1.16-dev (2025-06-13)


### Features

- Added support for Environment resources to track repository environments
- Added support for Deployment resources with environment tracking
- Implemented deployment and environment webhook processors for real-time updates


## 0.1.15-dev (2025-06-12)


### Features

- Added support for Tag resources to track repository tags
- Added support for Release resources with state-based filtering (created, edited, deleted)
- Added support for Branch resources to track repository branches
- Implemented tag, release, and branch webhook processors for real-time updates


## 0.1.14-dev (2025-06-11)


### Improvements

- Added support for Issue resources with state-based filtering (open, closed, all)
- Implemented issue webhook processor for real-time updates


## 0.1.13-dev (2025-06-11)


### Features

- Added support for Pull Request resources with state-based filtering (open, closed, all)
- Implemented pull request webhook processor for real-time updates


## 0.1.12-dev (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.8


## 0.1.11-dev (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.7


## 0.1.10-dev (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.6


## 0.1.9-dev (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.5


## 0.1.8-dev (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.4


## 0.1.7-dev (2025-06-08)


### Improvements

- Bumped ocean version to ^0.24.3


## 0.1.6-dev (2025-06-04)


### Improvements

- Bumped ocean version to ^0.24.2


## 0.1.5-dev (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.1


## 0.1.4-dev (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.0


## 0.1.3-dev (2025-06-01)


### Improvements

- Bumped ocean version to ^0.23.5


## 0.1.2-dev (2025-05-30)


### Bug Fixes

- Fix timezone inconsistency issue while checking for expired Github App token (PORT-14913)


### Improvements

- Removed `Optional` from `AbstractGithubExporter` options to enforce stricter type adherence for concrete exporters.


## 0.1.1-dev (2025-05-29)


### Improvements

- Bumped ocean version to ^0.23.4


## 0.1.0-dev (2025-05-28)


### Features

- Created GitHub Ocean integration with support for Repository
- Added support for repository webhook event processor
- Add Tests for client and base webhook processor
- Added support for authenticating as a GitHub App
