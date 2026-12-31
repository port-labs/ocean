# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.6.26 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.6.25 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.6.24 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.6.23 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.6.22 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.6.21 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.6.20 (2026-12-27)


### Improvements

- Renamed the integration display name to "Grok Build Cloud Agents" (display only; identifiers and config keys are unchanged)


## 0.6.19 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.6.18 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.6.17 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.6.16 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.6.15 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.6.14 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.6.13 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.6.12 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.6.11 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.6.10 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.6.9 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.6.8 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.6.7 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.6.6 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.6.5 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.6.4 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.6.3 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.6.2 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.6.1 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.6.0 (2026-12-08)


### Features

- >-
    Extend reportCompletion on v1 create_agent and trigger_agent to poll the v1 run
    API until completion; v0 continues to use webhooks.


## 0.5.1 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.5.0 (2026-12-03)


### Features

- Added cancel_agent action to cancel an active v1 run or stop a running v0 cloud agent.


## 0.4.0 (2026-12-02)


### Features

- >-
    Add enablePortMcp on create_agent and trigger_agent to inject Port MCP as an
    HTTP mcpServers entry with the workflow run's Port access token (v0/v1 launch
    and v1 follow-up).


## 0.3.2 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.3.1 (2026-11-30)


### Improvements

- Self-service action inputs now extend Ocean core AbstractActionInput for consistent validation errors.


## 0.3.0 (2026-11-30)


### Features

- >-
    trigger_agent can launch a new Cursor cloud agent or send a follow-up when
    agentId is set. Omit or leave agentId blank to launch (apiVersion and workspace
    fields); reuse the same create handlers as create_agent. Follow-up behavior is
    unchanged.


## 0.2.53 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.2.52 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.2.51 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.2.50 (2026-11-26)


### Improvements

- Reorganize integration code under the cursor_cloud_agents package


## 0.2.49 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.2.48 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.2.47 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.2.46 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.2.45 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.2.44 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.2.43 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.2.42 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.2.41 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.2.40 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.2.39 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.2.38 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.2.37 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.2.36 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.2.35 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.2.34 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.2.33 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.2.32 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.2.31 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.2.30 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.2.29 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.2.28 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.2.27 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.2.26 (2026-11-04)


### Bug Fixes

- >-
    Prevent duplicate Cursor agents when create/trigger POSTs time out by disabling
    HTTP retries on non-idempotent agent mutations and using Ocean client_timeout
    for Cursor API calls.


## 0.2.25 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.2.24 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.2.23 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.2.22 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.2.21 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.2.20 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.2.19 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.2.18 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.2.17 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.2.16 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.2.15 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.2.14 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.2.13 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.2.12 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.2.11 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.2.10 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.2.9 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.2.8 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.2.7 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 0.2.6 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 0.2.5 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 0.2.4 (2026-10-06)


### Bug Fixes

- Bumped pytest to ^9.1.1 to fix CVE-2025-71176 (GHSA-6w46-j5rx-g56g)


## 0.2.3 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 0.2.2 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 0.2.1 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 0.2.0 (2026-10-01)


### Improvements

- Added run logs and status labels to the create_agent and trigger_agent actions, so Port shows when an agent is being launched, running, or finished


## 0.1.47 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 0.1.46 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 0.1.45 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 0.1.44 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 0.1.43 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 0.1.42 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 0.1.41 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 0.1.40 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 0.1.39 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 0.1.38 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 0.1.37 (2026-09-10)


### Bug Fixes

- Add IDLE to the cursor_agent blueprint and map v0 run lifecycle statuses to v1 agent lifecycle values on webhook and action upserts.


## 0.1.36 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 0.1.35 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 0.1.34 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 0.1.33 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 0.1.32 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 0.1.31 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 0.1.30 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 0.1.29 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 0.1.28 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 0.1.27 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 0.1.26 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 0.1.25 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 0.1.24 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 0.1.23 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 0.1.22 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 0.1.21 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 0.1.20 (2026-08-20)


### Bug Fixes

- Use a static /integration/webhook URL and the configured webhookSigningSecret so SaaS Redis live-events can complete reportCompletion runs.


## 0.1.19 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 0.1.18 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 0.1.17 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 0.1.16 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 0.1.15 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 0.1.14 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 0.1.13 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 0.1.12 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 0.1.11 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 0.1.10 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 0.1.9 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 0.1.8 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 0.1.7 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 0.1.6 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 0.1.5 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 0.1.4 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 0.1.3 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.1.2 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 0.1.1 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 0.1.0 (2026-07-19)


### Features

- Added resync support for the `agent` and `run` kinds via the Cursor Cloud Agents v1 API. Run resync enriches each run with per-run token usage from `GET /v1/agents/{id}/usage`.
- Added live-events (webhook) support that completes `create_agent`/`trigger_agent` Port workflow runs when `reportCompletion` is enabled on v0-created agents, and best-effort upserts `cursor_agent` / `cursor_run` catalog entities on terminal webhooks. Optionally configure `webhookSigningSecret` to sign outgoing callbacks and verify incoming webhooks; when unset, signature verification is skipped.
- Added two integration actions, `create_agent` and `trigger_agent`, invokable from Port workflows. `create_agent` takes an explicit `apiVersion` (`v0` or `v1`); `reportCompletion` only applies on v0 create (webhook tracking). `trigger_agent` always uses the v1 follow-up API; `reportCompletion` on trigger waits for the agent-level webhook when the agent was v0-created with tracking.
- `create_agent` and `trigger_agent` best-effort upsert `cursor_agent` / `cursor_run` catalog entities immediately after the Cursor API call.
