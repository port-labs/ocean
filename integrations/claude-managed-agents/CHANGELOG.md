# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.19.23 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.19.22 (2026-12-31)


### Bug Fixes

- Fix Claude session logs not showing while the session runs, and free the live stream slot when Claude rejects a request


## 0.19.21 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.19.20 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.19.19 (2026-12-29)


### Bug Fixes

- Post Claude session logs to the Port run while the session runs, including one line per tool call, instead of only when it ends


## 0.19.18 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.19.17 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.19.16 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.19.15 (2026-12-27)


### Bug Fixes

- Factory stages with many skills no longer fail to start with `display_name: maximum string length is 255`. A virtual MCP credential's name now uses a hash of its URL in place of the query.


## 0.19.14 (2026-12-27)


### Improvements

- The trigger agent action now deletes unused virtual MCP credentials from its vault, not only the factory executer's, so a vault does not fill up as factory stages change their MCP servers (#99572827)


## 0.19.13 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.19.12 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.19.11 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.19.10 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.19.9 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.19.8 (2026-12-23)


### Improvements

- Prune the vault credentials of the software factory executer MCP server before adding one, deleting those unused for 7 days and keeping at most 10, so a vault doesn't reach its limit of 20 credentials


## 0.19.7 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.19.6 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.19.5 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.19.4 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.19.3 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.19.2 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.19.1 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.19.0 (2026-12-14)


### Breaking Changes

- >-
    Removed virtualMcpServerIds and enablePortMcp from create, update, and trigger_agent;
    Port MCP is no longer written to the agent resource. trigger_agent accepts mcpServers
    (full URLs) for per-session MCP via agent overrides; when omitted, sessions whose
    workflow node has executionIdentity get Port MCP by default (pass an empty list to
    opt out). Port URLs require executionIdentity on the workflow node.


## 0.18.14 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.18.13 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.18.12 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.18.11 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.18.10 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.18.9 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.18.8 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.18.7 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.18.6 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.18.5 (2026-11-30)


### Improvements

- Self-service action inputs now extend Ocean core AbstractActionInput for consistent validation errors.


## 0.18.4 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.18.3 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.18.2 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.18.1 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.18.0 (2026-11-25)


### Improvements

- Session relations in the default mapping now use search relations on `$identifier`, so a session whose agent, environment, vault or memory store is not in the catalog (for example because it is archived) is ingested with that relation empty instead of failing. Added an `archived` boolean property to the agent, environment, vault, memory store and session blueprints, and webhooks and the archive agent action now honor `includeArchived`. Existing installations keep their current mapping until it is updated.


## 0.17.19 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.17.18 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.17.17 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.17.16 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.17.15 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.17.14 (2026-11-22)


### Bug Fixes

- Serialize Port MCP vault credential remint per vault and retry Anthropic 409 concurrent-modification errors so parallel trigger_agent runs sharing a service-account vault do not fail


## 0.17.13 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.17.12 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.17.11 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.17.10 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.17.9 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.17.8 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.17.7 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.17.6 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.17.5 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.17.4 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.17.3 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.17.2 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.17.1 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.17.0 (2026-11-09)


### Features

- Added gitAccessToken on trigger_agent so sessions can inject auth into github_repository mounts


## 0.16.2 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.16.1 (2026-11-09)


### Improvements

- Moved files into subdirectory to avoid local development import conflicts with other integrations


## 0.16.0 (2026-11-08)


### Features

- Add virtual MCP server support via virtualMcpServerIds on create, update, and trigger agent actions.


## 0.15.5 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.15.4 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.15.3 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.15.2 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.15.1 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.15.0 (2026-11-02)


### Features

- Send the Port images that a prompt links to as image content blocks, labeled in the prompt as `[Image N: description]`


## 0.14.1 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.14.0 (2026-11-01)


### Features

- Report per-trigger relative session cost/tokens on trigger_agent completion and map cumulative session list cost onto claude_session entities.


## 0.13.4 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.13.3 (2026-10-29)


### Bug Fixes

- Match Port MCP vault credentials by exact URL and skip agent Port MCP ensure when execution identity is missing


## 0.13.2 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.13.1 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.13.0 (2026-10-25)


### Features

- Add managed Port MCP credentials for Claude agent sessions


## 0.12.6 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.12.5 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.12.4 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.12.3 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.12.2 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.12.1 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.12.0 (2026-10-21)


### Features

- Stream agent messages and session errors to Port workflow run logs in near-real-time during trigger_agent sessions.


## 0.11.3 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.11.2 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.11.1 (2026-10-19)


### Improvements

- Added `defaultInstallationId` (`claude-mngd-agnts`) to the integration spec so Port can default the installation identifier to a value within the 20-character limit


## 0.11.0 (2026-10-19)


### Features

- Post agent messages and session errors as workflow node run logs when a trigger_agent session completes.


## 0.10.3 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.10.2 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.10.1 (2026-10-13)


### Features

- Add agent, environment, and memory_store live-event webhook processors


## 0.10.0 (2026-10-13)


### Features

- Upsert Claude Platform webhooks on start and persist signing secrets on SaaS, including integrationSpec backfill when missing


## 0.9.3 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.9.2 (2026-10-12)


### Bug Fixes

- Fix UpdateEnvironmentExecutor calling `.to_dict()` on a plain dict returned by the Anthropic client; add unit tests for archive_agent, update_agent, create_environment, update_environment, and delete_environment executors


## 0.9.1 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.9.0 (2026-10-11)


### Features

- Added an update_environment action that updates a Claude managed environment's configuration with optimistic concurrency


## 0.8.0 (2026-10-11)


### Features

- Added standard `trigger_agent` completion output fields (`url`, `input_tokens`, `output_tokens`, `cost_usd`) from the Claude session retrieve, using Anthropic list-cost cents converted to USD.


## 0.7.0 (2026-10-11)


### Features

- Added a delete_environment action that permanently deletes a Claude managed environment and removes it from the catalog


## 0.6.1 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 0.6.0 (2026-10-08)


### Features

- Added a create_environment action that creates a new Claude managed environment defining the container configuration for agent sessions


## 0.5.1 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 0.5.0 (2026-10-07)


### Features

- Added an update_agent action that updates a Claude managed agent's name, model, system prompt, or advanced configuration


## 0.4.1 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 0.4.0 (2026-10-06)


### Features

- Added an archive_agent action that permanently archives a Claude managed agent, making it read-only and preventing new sessions from referencing it


## 0.3.5 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 0.3.4 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 0.3.3 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 0.3.2 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 0.3.1 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 0.3.0 (2026-09-30)


### Features

- Added cancel_session action to cancel a running Claude managed agent session


## 0.2.8 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 0.2.7 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 0.2.6 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 0.2.5 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 0.2.4 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 0.2.3 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 0.2.2 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 0.2.1 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 0.2.0 (2026-09-10)


### Improvements

- Added run logs and status labels to the create_agent and trigger_agent actions, so Port shows when an agent session is starting, running, or finished


## 0.1.63 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 0.1.62 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 0.1.61 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 0.1.60 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 0.1.59 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 0.1.58 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 0.1.57 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 0.1.56 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 0.1.55 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 0.1.54 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 0.1.53 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 0.1.52 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 0.1.51 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 0.1.50 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 0.1.49 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 0.1.48 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 0.1.47 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 0.1.46 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 0.1.45 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 0.1.44 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 0.1.43 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 0.1.42 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 0.1.41 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 0.1.40 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 0.1.39 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 0.1.38 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 0.1.37 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 0.1.36 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 0.1.35 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 0.1.34 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 0.1.33 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 0.1.32 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 0.1.31 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.1.30 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 0.1.29 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 0.1.28 (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 0.1.27 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 0.1.26 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 0.1.25 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 0.1.24 (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 0.1.23 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 0.1.22 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 0.1.21 (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 0.1.20 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 0.1.19 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 0.1.18 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 0.1.17 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 0.1.16 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 0.1.15 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 0.1.14 (2026-07-21)


### Improvements

- Upgraded integration dependencies (#1)


## 0.1.13 (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 0.1.12 (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


## 0.1.11 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.3


## 0.1.10 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.2


## 0.1.9 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.1


## 0.1.8 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.45.0


## 0.1.7 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.44.14


## 0.1.6 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.13


## 0.1.5 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.12


## 0.1.4 (2026-07-13)


### Improvements

- Bumped ocean version to ^0.44.11


## 0.1.3 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.10


## 0.1.2 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.9


## 0.1.1 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.8


## 0.1.0 (2026-06-28)


### Features

- Added resync support for the `agent`, `environment`, `session`, `vault`, `memory-store` and `skill` kinds via the official Anthropic Python SDK (Managed Agents beta).
- Added live-events (webhooks) support that keeps `session` and `vault` entities up to date and reports `trigger_agent` node-run status back to Port.
- Added two integration actions, `create_agent` and `trigger_agent`, invokable from Port workflows.
