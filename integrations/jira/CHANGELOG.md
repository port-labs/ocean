# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.19.1 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.19.0 (2026-12-31)


### Improvements

- Aligned the default blueprints and mapping with the defaults Port creates when it sets up the integration, so new installations start with the same data model. Removed the jiraTeam blueprint and team kind from the defaults, and renamed the issue relations to jira_user_assignee and jira_user_reporter


## 0.18.32 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.18.31 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.18.30 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.18.29 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.18.28 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.18.27 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.18.26 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.18.25 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.18.24 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.18.23 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.18.22 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.18.21 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.18.20 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.18.19 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.18.18 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.18.17 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.18.16 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.18.15 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.18.14 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.18.13 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.18.12 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.18.11 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.18.10 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.18.9 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.18.8 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.18.7 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.18.6 (2026-11-30)


### Improvements

- Self-service action inputs now extend Ocean core AbstractActionInput for consistent validation errors.


## 0.18.5 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.18.4 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.18.3 (2026-11-29)


### Bug Fixes

- >-
    Pass the required siteId query parameter when calling the Atlassian Teams API
    so the team kind can sync after Atlassian's SITE_ID_REQUIRED_FOR_TEAM_API change.


## 0.18.2 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.18.1 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.18.0 (2026-11-26)


### Features

- Wire Jira into the centralized rate limiter. The integration credential has one Redis pool per Jira site, admission runs before each retry, and the local limiter stays as the fallback.


## 0.17.10 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.17.9 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.17.8 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.17.7 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.17.6 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.17.5 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.17.4 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.17.3 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.17.2 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.17.1 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.17.0 (2026-11-15)


### Features

- Attach issue comments with includeComments and map them via itemsToParse


## 0.16.23 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.16.22 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.16.21 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.16.20 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.16.19 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.16.18 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.16.17 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.16.16 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.16.15 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.16.14 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.16.13 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.16.12 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.16.11 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.16.10 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.16.9 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.16.8 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.16.7 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.16.6 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.16.5 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.16.4 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.16.3 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.16.2 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.16.1 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.16.0 (2026-10-21)


### Features

- Added incremental sync for the `issue`, `backlog`, and `worklog` kinds, fetching only issues updated since the stored cursor within the configured JQL scope. Deletions and backlog membership changes apply on the next full resync.


## 0.15.19 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.15.18 (2026-10-20)


### Improvements

- Clarify Test Connection auth failures by guiding users on bad URL (404) vs credentials/scope (401)


## 0.15.17 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.15.16 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.15.15 (2026-10-20)


### Features

- Added empty scopes to spec file to match new typing requirements for test connection supported integrations


## 0.15.14 (2026-10-19)


### Improvements

- Supply Jira-specific compact live-event log identifiers via JiraAbstractWebhookProcessor when dual-gated payload logging is enabled in Ocean core.


## 0.15.13 (2026-10-19)


### Improvements

- Include the required API token scope when Jira Test Connection fails on /myself (read:jira-user) or /mypermissions (read:jira-work)


## 0.15.12 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.15.11 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.15.10 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.15.9 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.15.8 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 0.15.7 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 0.15.6 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 0.15.5 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 0.15.4 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 0.15.3 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 0.15.2 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 0.15.1 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 0.15.0 (2026-09-29)


### Features

- Enabled test connection so Port can run connection health probes for this integration.


## 0.14.4 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 0.14.3 (2026-09-28)


### Bug Fixes

- Remove OAuth minimumScheduledResyncInterval so SaaS OAuth installs are not forced to a 2h resync floor


## 0.14.2 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 0.14.1 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 0.14.0 (2026-09-22)


### Features

- Added a delete_issue action for deleting Jira issues from Port


## 0.13.0 (2026-09-22)


### Features

- Added parentKey and arbitrary fields support to the create_issue action


## 0.12.1 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 0.12.0 (2026-09-22)


### Features

- Added an update_issue action that updates Jira issue fields from Port


## 0.11.0 (2026-09-22)


### Features

- Added an add_comment action for adding comments to Jira issues from Port


## 0.10.0 (2026-09-20)


### Features

- Added a change_issue_status action for updating Jira issue statuses from Port


## 0.9.4 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 0.9.3 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 0.9.2 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 0.9.1 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 0.9.0 (2026-09-07)


### Features

- Added actions support with a create_issue action for creating Jira issues


## 0.8.5 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 0.8.4 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 0.8.3 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 0.8.2 (2026-09-06)


### Improvements

- Use new core probe util to populate scopeless kinds


## 0.8.1 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 0.8.0 (2026-09-03)


### Features

- Add Jira probe handler that verifies authentication, checks per-resource Jira permissions, and validates Atlassian Teams API access when syncing teams


## 0.7.112 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 0.7.111 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 0.7.110 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 0.7.109 (2026-09-01)


### Improvements

- Rename debug.py to debug_resync.py and add debug_probe.py for local probe runs


## 0.7.108 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 0.7.107 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 0.7.106 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 0.7.105 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 0.7.104 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 0.7.103 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 0.7.102 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 0.7.101 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 0.7.100 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 0.7.99 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 0.7.98 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 0.7.97 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 0.7.96 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 0.7.95 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 0.7.94 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 0.7.93 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 0.7.92 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 0.7.91 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 0.7.90 (2026-08-11)


### Improvements

- Add integration tests for the Jira integration


## 0.7.89 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 0.7.88 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 0.7.87 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 0.7.86 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 0.7.85 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 0.7.84 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 0.7.83 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 0.7.82 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.7.81 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 0.7.80 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 0.7.79 (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 0.7.78 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 0.7.77 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 0.7.76 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 0.7.75 (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 0.7.74 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 0.7.73 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 0.7.72 (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 0.7.71 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 0.7.70 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 0.7.69 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 0.7.68 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 0.7.67 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 0.7.66 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 0.7.65 (2026-07-21)


### Improvements

- Upgraded integration dependencies (#1)


## 0.7.64 (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 0.7.63 (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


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


## 0.7.45 (2026-06-25)


### Improvements

- Bumped ocean version to ^0.44.1


## 0.7.44 (2026-06-25)


### Improvements

- All Pydantic imports modified to v1 in order to allow for gradual migration to v2


## 0.7.43 (2026-06-22)


### Improvements

- Bumped ocean version to ^0.43.19


## 0.7.42 (2026-06-15)


### Improvements

- Added support for the `component` kind, enabling syncing of project components into Port with issue counts, lead assignments, and assignee routing configuration.


## 0.7.41 (2026-06-15)


### Improvements

- Bumped ocean version to ^0.43.18


## 0.7.40 (2026-06-11)


### Improvements

- Bumped ocean version to ^0.43.17


## 0.7.39 (2026-06-09)


### Improvements

- Bumped ocean version to ^0.43.16


## 0.7.38 (2026-06-07)


### Improvements

- Bumped ocean version to ^0.43.15


## 0.7.37 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.14


## 0.7.36 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.13


## 0.7.35 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.12


## 0.7.34 (2026-06-02)


### Improvements

- Added `sprint` kind to sync Jira sprints into Port using the Jira Software Cloud Agile REST API.


## 0.7.33 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.11


## 0.7.32 (2026-06-01)


### Improvements

- Bumped ocean version to ^0.43.10


## 0.7.31 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.9


## 0.7.30 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.8


## 0.7.29 (2026-05-31)


### Improvements

- Added `backlog` kind to sync Backlog issues into Port using the Jira Software Cloud REST API.


## 0.7.28 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.7


## 0.7.27 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.6


## 0.7.26 (2026-05-29)


### Improvements

- Bumped ocean version to ^0.43.4


## 0.7.25 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.3


## 0.7.24 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.2


## 0.7.23 (2026-05-26)


### Improvements

- Bumped ocean version to ^0.43.1


## 0.7.22 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.43.0


## 0.7.21 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.11


## 0.7.20 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.10


## 0.7.19 (2026-05-24)


### Improvements

- Bumped ocean version to ^0.42.9


## 0.7.18 (2026-05-22)


### Improvements

- Added support for syncing Jira Epics as a new `epic` kind in Port.


## 0.7.17 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.8


## 0.7.16 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.7


## 0.7.15 (2026-05-20)


### Improvements

- Added support for Issue Worklogs to sync worklog entries from Jira issues into Port, including worklog author, time spent, and comments. This allows teams to track time spent on issues directly within Port and gain insights into effort distribution across projects and tasks.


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


### Improvements

- Added `board` kind to sync Jira boards into Port using the Jira Software Cloud Agile REST API.


## 0.6.26 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.3


## 0.6.25 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.2


## 0.6.24 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.1


## 0.6.23 (2026-04-20)


### Improvements

- Bumped ocean version to ^0.41.0


## 0.6.22 (2026-04-19)


### Improvements

- After OAuth token refresh on 401 retry, persist bearer auth on the Jira HTTP client so new requests use the updated access token without repeating failed attempts.


## 0.6.21 (2026-04-17)


### Bug Fixes

- Fix selector propagation for Jira


## 0.6.20 (2026-04-16)


### Improvements

- Bumped ocean version to ^0.40.7


## 0.6.19 (2026-04-15)


### Improvements

- Bumped ocean version to ^0.40.6


## 0.6.18 (2026-04-12)


### Improvements

- Bumped ocean version to ^0.40.5


## 0.6.17 (2026-04-09)


### Improvements

- Bumped ocean version to ^0.40.4


## 0.6.16 (2026-04-08)


### Improvements

- Bumped ocean version to ^0.40.3


## 0.6.15 (2026-04-07)


### Improvements

- Enhanced logging to provide clearer and more detailed insights into OAUTH processes


## 0.6.14 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.2


## 0.6.13 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.1


## 0.6.12 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.0


## 0.6.11 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.39.1


## 0.6.10 (2026-04-05)


### Improvements

- Bumped ocean version to ^0.39.0


## 0.6.9 (2026-04-01)


### Bug Fixes

- Fixed Jira OAuth sync abort on 401 by marking JQL search POST requests as retryable so token refresh is triggered correctly without affecting non-idempotent POST operations like webhook creation


## 0.6.8 (2026-03-30)


### Improvements

- Bumped ocean version to ^0.38.27


## 0.6.7 (2026-03-29)


### Bug Fixes

- Fixed rate limiter crashing on responses without rate limit headers (`int() argument must be a string, not 'NoneType'`).
- Removed unsupported legacy beta header fallback (`X-Beta-RateLimit-*`) and aligned with official Jira Cloud rate limit headers.
- Fixed conftest mock patching the wrong module (`port_ocean.helpers.async_client` → `port_ocean.utils.async_http`).


## 0.6.6 (2026-03-25)


### Improvements

- Bumped ocean version to ^0.38.24


## 0.6.5 (2026-03-24)


### Improvements

- Renamed the `version` kind to `release`.


## 0.6.4 (2026-03-22)


### Improvements

- Switched issue search to POST `/rest/api/3/search/jql` to avoid URL length limits
- Unified reconcile and paginated issue search into `get_paginated_issues`


## 0.6.3 (2026-03-24)


### Improvements

- Bumped ocean version to ^0.38.23


## 0.6.3 (2026-03-22)


### Improvements

- Renamed the `version` kind to `release`.


## 0.6.2 (2026-03-22)


### Improvements

- Bumped ocean version to ^0.38.22


## 0.6.1 (2026-03-19)


### Improvements

- Bumped ocean version to ^0.38.21


## 0.6.0 (2026-03-11)


### Features

- Added `version` as a standalone kind to sync Jira project releases as entities in Port.


## 0.5.100 (2026-03-17)


### Improvements

- Issue webhook: log Jira webhook headers (x-atlassian-webhook-identifier, flow, retry) and issue key for traceability when authenticating.


## 0.5.99 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.20


## 0.5.98 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.19


## 0.5.97 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.18


## 0.5.96 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.17


## 0.5.95 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.16


## 0.5.94 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.14


## 0.5.93 (2026-03-12)


### Improvements

- Bumped ocean version to ^0.38.12


## 0.5.92 (2026-03-11)


### Improvements

- Bumped ocean version to ^0.38.11


## 0.5.91 (2026-03-10)


### Improvements

- Bumped ocean version to ^0.38.10


## 0.5.90 (2026-03-09)


### Improvements

- Bumped ocean version to ^0.38.9


## 0.5.89 (2026-03-08)


### Improvements

- Bumped ocean version to ^0.38.7


## 0.5.88 (2026-03-04)


### Improvements

- Added webhook validation logging on startup to detect Jira-side misconfigurations (JQL filters, disabled webhooks, mismatched events)


## 0.5.87 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.6


## 0.5.86 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.5


## 0.5.85 (2026-03-02)


### Improvements

- Bumped ocean version to ^0.38.4


## 0.5.84 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.3


## 0.5.83 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.2


## 0.5.82 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.1


## 0.5.81 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.0


## 0.5.80 (2026-02-25)


### Improvements

- Bumped ocean version to ^0.37.3


## 0.5.79 (2026-02-24)


### Improvements

- Bumped ocean version to ^0.37.2


## 0.5.78 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.1


## 0.5.77 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.0


## 0.5.76 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.36.0


## 0.5.75 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.35.8


## 0.5.74 (2026-02-16)


### Bug Fixes

- Fixed webhook processor not syncing newly created issues due to Jira search index lag. Now uses POST /search/jql with reconcileIssues for read-after-write consistency.


## 0.5.73 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.7


## 0.5.72 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.6


## 0.5.71 (2026-02-12)


### Improvements

- Bumped ocean version to ^0.35.5


## 0.5.70 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.4


## 0.5.69 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.3


## 0.5.68 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.1


## 0.5.67 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.0


## 0.5.66 (2026-01-29)


### Improvements

- Bumped ocean version to ^0.34.0


## 0.5.65 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.1


## 0.5.64 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.0


## 0.5.63 (2026-01-26)


### Improvements

- Bumped ocean version to ^0.32.17


## 0.5.62 (2026-01-22)


### Improvements

- Bumped ocean version to ^0.32.16


## 0.5.61 (2026-01-21)


### Improvements

- Bumped ocean version to ^0.32.15


## 0.5.60 (2026-01-20)


### Improvements

- Bumped ocean version to ^0.32.14


## 0.5.59 (2026-01-16)


### Improvements

- Bumped ocean version to ^0.32.13


## 0.5.58 (2026-01-15)


### Improvements

- Bumped ocean version to ^0.32.12


## 0.5.57 (2026-01-14)


### Improvements

- Bumped ocean version to ^0.32.11


## 0.5.56 (2026-01-11)


### Improvements

- Bumped ocean version to ^0.32.10


## 0.5.55 (2025-12-24)


### Improvements

- Bumped ocean version to ^0.32.9


## 0.5.54 (2025-12-23)


### Improvements

- Bumped ocean version to ^0.32.8


## 0.5.53 (2025-12-22)


### Improvements

- Bumped ocean version to ^0.32.7


## 0.5.52 (2025-12-18)


### Improvements

- Bumped ocean version to ^0.32.5


## 0.5.51 (2025-12-16)


### Improvements

- Bumped ocean version to ^0.32.4


## 0.5.50 (2025-12-15)


### Improvements

- Bumped ocean version to ^0.32.3


## 0.5.49 (2025-12-14)


### Improvements

- Bumped ocean version to ^0.32.2


## 0.5.48 (2025-12-10)


### Improvements

- Bumped ocean version to ^0.32.1


## 0.5.47 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.32.0


## 0.5.46 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.7


## 0.5.45 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.6


## 0.5.44 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.4


## 0.5.43 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.3


## 0.5.42 (2025-12-07)


### Improvements

- Bumped ocean version to ^0.31.2


## 0.5.41 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.1


## 0.5.40 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.0


## 0.5.39 (2025-12-03)


### Improvements

- Bumped ocean version to ^0.30.7


## 0.5.38 (2025-12-01)


### Improvements

- Bumped ocean version to ^0.30.6


## 0.5.37 (2025-11-27)


### Improvements

- Bumped ocean version to ^0.30.5


## 0.5.36 (2025-11-26)


### Improvements

- Bumped ocean version to ^0.30.4


## 0.5.35 (2025-11-25)


### Improvements

- Bumped ocean version to ^0.30.3


## 0.5.34 (2025-11-24)


### Improvements

- Bumped ocean version to ^0.30.2


## 0.5.33 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.1


## 0.5.32 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.0


## 0.5.31 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.29.10


## 0.5.30 (2025-11-20)


### Improvements

- Bumped ocean version to ^0.29.9


## 0.5.29 (2025-11-19)


### Improvements

- Bumped ocean version to ^0.29.8


## 0.5.28 (2025-11-18)


### Improvements

- Bumped ocean version to ^0.29.7


## 0.5.27 (2025-11-17)


### Improvements

- Bumped ocean version to ^0.29.6


## 0.5.26 (2025-11-10)


### Improvements

- Added rate limiter to Jira client


## 0.5.25 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.5


## 0.5.24 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.4


## 0.5.23 (2025-11-09)


### Improvements

- Bumped starlette version to 0.49.3


## 0.5.22 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.3


## 0.5.21 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.2


## 0.5.20 (2025-11-06)


### Improvements

- Bumped ocean version to ^0.29.1


## 0.5.19 (2025-11-04)


### Improvements

- Bumped ocean version to ^0.29.0


## 0.5.18 (2025-11-03)


### Bug Fixes

- Fix bug Jira cannot ingest issues when the jql selector empty


## 0.5.17 (2025-11-02)


### Improvements

- Bumped ocean version to ^0.28.19


## 0.5.16 (2025-10-27)


### Improvements

- Bumped ocean version to ^0.28.18


## 0.5.15 (2025-10-26)


### Improvements

- Bumped ocean version to ^0.28.17


## 0.5.14 (2025-10-21)


### Improvements

- Bumped ocean version to ^0.28.16


## 0.5.13 (2025-10-20)


### Improvements

- Bumped ocean version to ^0.28.15


## 0.5.12 (2025-10-15)


### Improvements

- Bumped ocean version to ^0.28.14


## 0.5.11 (2025-09-30)


### Improvements

- Bumped ocean version to ^0.28.12


## 0.5.10 (2025-09-28)


### Improvements

- Bumped ocean version to ^0.28.11


## 0.5.9 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.9


## 0.5.8 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.8


## 0.5.7 (2025-09-25)


### Bug Fixes

- Fix bug Jira cannot ingest issues when the jql selector is empty


## 0.5.6 (2025-09-17)


### Improvements

- Bumped ocean version to ^0.28.7


## 0.5.5 (2025-09-16)


### Improvements

- Bumped ocean version to ^0.28.5


## 0.5.4 (2025-09-10)


### Improvements

- Bumped ocean version to ^0.28.4


## 0.5.3 (2025-09-08)


### Improvements

- Bumped ocean version to ^0.28.3


## 0.5.2 (2025-08-28)


### Improvements

- Bumped ocean version to ^0.28.2


## 0.5.1 (2025-08-27)


### Improvements

- Bumped ocean version to ^0.28.1


## 0.5.0 (2025-08-27)


### Improvements

- Added new optional `expand` selector flag for enriching Issues


## 0.4.61 (2025-08-25)


### Improvements

- Bumped ocean version to ^0.28.0


## 0.4.60 (2025-08-24)


### Improvements

- Bumped ocean version to ^0.27.10


## 0.4.59 (2025-08-20)


### Improvements

- Bumped ocean version to ^0.27.9


## 0.4.58 (2025-08-18)


### Improvements

- Bumped ocean version to ^0.27.8


## 0.4.57 (2025-08-17)


### Improvements

- Bumped ocean version to ^0.27.7


## 0.4.56 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.6


## 0.4.55 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.5


## 0.4.54 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.3


## 0.4.53 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.2


## 0.4.52 (2025-08-07)


### Improvements

- Bumped ocean version to ^0.27.1


## 0.4.51 (2025-08-05)


### Improvements

- Bumped ocean version to ^0.27.0


## 0.4.50 (2025-08-04)


### Improvements

- Bumped ocean version to ^0.26.3


## 0.4.49 (2025-08-03)


### Improvements

- Added explicit query params for tabs selection on intallationDocs


## 0.4.48 (2025-08-03)


### Improvements

- Bumped ocean version to ^0.26.2


## 0.4.47 (2025-08-03)


### Improvements

- Aligned installationDocs param with convensions


## 0.4.46 (2025-07-27)


### Bug Fixes

- Restructured changed specs installationDocs param


## 0.4.45 (2025-07-27)


### Improvements

- Added support for installationDocs param for feature embed docs in installation


## 0.4.44 (2025-07-20)


### Improvements

- Bumped ocean version to ^0.26.1


## 0.4.43 (2025-07-16)


### Improvements

- Bumped ocean version to ^0.25.5


## 0.4.42 (2025-07-10)


### Bug Fixes

-  Fixes JQL bug in Jira integration by properly wrapping user filters in parentheses before appending the issue key, ensuring correct issue fetching during live events.


## 0.4.41 (2025-07-07)


### Improvements

- Bumped ocean version to ^0.25.0


## 0.4.40 (2025-07-02)


### Bug Fixes

-  Fix `JIRA_HOST` from str type to url


## 0.4.39 (2025-07-02)


### Improvements

- Bumped ocean version to ^0.24.22


## 0.4.38 (2025-06-30)


### Improvements

- Bumped ocean version to ^0.24.21


## 0.4.37 (2025-06-26)


### Improvements

- Bumped ocean version to ^0.24.20


## 0.4.36 (2025-06-25)


### Improvements

- Bumped ocean version to ^0.24.19


## 0.4.35 (2025-06-24)


### Improvements

- Bumped ocean version to ^0.24.18


## 0.4.34 (2025-06-23)


### Bug Fixes

- Fixed pagination for teams list and team members API


## 0.4.33 (2025-06-23)


### Improvements

- Bumped ocean version to ^0.24.17


## 0.4.32 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.16


## 0.4.31 (2025-06-22)


### Improvements

- Upgraded integration requests dependency (#1)


## 0.4.30 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.15


## 0.4.29 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.4.28 (2025-06-19)


### Improvements

- If webhook destination already exsits added warning message and suggestion to contact support if customer needs to change the destination.


## 0.4.28 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.4.27 (2025-06-16)


### Improvements

- Bumped ocean version to ^0.24.11


## 0.4.26 (2025-06-15)


### Improvements

- Bumped ocean version to ^0.24.10


## 0.4.25 (2025-06-09)


### Bug Fixes

- Removed webhook permission check from OAuth enabled integrations to prevent unnecessary webhook permission validation for OAuth-based connections, as OAuth already handles appropriate permission scopes during authentication


## 0.4.24 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.8


## 0.4.23 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.7


## 0.4.22 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.6


## 0.4.21 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.5


## 0.4.20 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.4


## 0.4.19 (2025-06-08)


### Improvements

- Bumped ocean version to ^0.24.3


## 0.4.18 (2025-06-05)


### Bug Fixes

- Fixed bug where OAuth mode was incorrectly determined based on URL instead of actual OAuth configuration


## 0.4.17 (2025-06-04)


### Improvements

- Bumped ocean version to ^0.24.2


## 0.4.16 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.1


## 0.4.15 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.0


## 0.4.14 (2025-06-01)


### Improvements

- Bumped ocean version to ^0.23.5


## 0.4.13 (2025-05-29)


### Improvements

- Bumped ocean version to ^0.23.4


## 0.4.12 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.3


## 0.4.11 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.2


## 0.4.10 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.1


## 0.4.9 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.0


## 0.4.8 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.12


## 0.4.7 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.11


## 0.4.6 (2025-05-20)


### Bug Fixes

- Added permission check for webhook creation in `JiraClient`
- Updated `create_webhooks` to skip creation and log warning if user lacks `ADMINISTER` permission to prevent 403 stopping resync.


## 0.4.5 (2025-05-20)


### Improvements

- Bumped ocean version to ^0.22.10


## 0.4.4 (2025-05-19)


### Improvements

- Bumped ocean version to ^0.22.9


## 0.4.3 (2025-05-15)


### Improvements

- Bumped ocean version to ^0.22.8


## 0.4.2 (2025-05-12)


### Improvements

- Bumped ocean version to ^0.22.7


## 0.4.1 (2025-05-06)


### Improvements

- Bumped ocean version to ^0.22.6


## 0.4.0 (2025-04-29)


### Improvements

- Updated Jira integration to use new JQL search endpoint (/rest/api/3/search/jql) in preparation for May 1st, 2025 deprecation
- Added support for token-based pagination using nextPageToken
- Ensured consistent field selection with *all default

### Bug Fixes

- Fixed issue where fields parameter wasn't being passed correctly in webhook processor
- Updated tests to properly handle new endpoint parameters


## 0.3.18 (2025-04-27)


### Bug Fixes

- Removed httpx dependency to resolve h11 vulnerability


## 0.3.17 (2025-04-27)


### Bug Fixes

- Resolved "h11 accepts some malformed Chunked-Encoding bodies" h11 vulnerability


### Improvements

- Bumped ocean version to ^0.22.5


## 0.3.16 (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.4


## 0.3.15 (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.3


## 0.3.14 (2025-04-07)


### Improvements

- Bumped ocean version to ^0.22.2


## 0.3.13 (2025-04-03)


### Improvements

- Bumped ocean version to ^0.22.1


## 0.3.12 (2025-03-24)


### Improvements

- Bumped ocean version to ^0.22.0


## 0.3.11 (2025-03-13)


### Improvements

- Bumped ocean version to ^0.21.5


## 0.3.10 (2025-03-12)


### Improvements

- Bumped ocean version to ^0.21.4


## 0.3.9 (2025-03-10)


### Improvements

- Bumped ocean version to ^0.21.3


## 0.3.8 (2025-03-09)


### Improvements

- Bumped ocean version to ^0.21.1


## 0.3.7 (2025-03-03)


### Improvements

- Bumped ocean version to ^0.21.0


## 0.3.6 (2025-02-27)


### Improvements

- Enabled live events for Jira Ocean SaaS installation


## 0.3.5 (2025-02-26)


### Improvements

- Bumped ocean version to ^0.20.4


## 0.3.4 (2025-02-25)


### Improvements

- Bumped ocean version to ^0.20.4


## 0.3.3 (2025-02-24)


### Improvements

- Bumped ocean version to ^0.20.3


## 0.3.2 (2025-02-24)


### Improvements

- Added support for OAuth live events for Jira using the webhooks api.
  - https://developer.atlassian.com/cloud/jira/platform/webhooks/#registering-a-webhook-using-the-rest-api--for-connect-and-oauth-2-0-apps-


## 0.3.1 (2025-02-23)


### Improvements

- Bumped ocean version to ^0.20.2


## 0.3.0 (2025-02-23)


### Improvements

- Introduced a standardized abstraction for Jira integration
- Added dedicated webhook processors for issues, projects, and users
- Refactored and modularized code for better maintainability
- Enhanced error handling and logging for webhook events


## 0.2.41 (2025-02-23)


### Improvements

- Bumped ocean version to ^0.20.1


## 0.2.40 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.20.0


## 0.2.39 (2025-02-19)


### Improvements

- Added base_url reference instead of app_host
- Made JiraClient inherit OAuthClient, and implement external access token prior to local jira token


## 0.2.38 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.3


## 0.2.37 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.2


## 0.2.36 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.1


## 0.2.35 (2025-02-13)


### Improvements

- Bumped cryptography version to ^44.0.1


## 0.2.34 (2025-02-09)


### Improvements

- Bumped ocean version to ^0.18.9


## 0.2.33 (2025-02-04)


### Improvements

- Bumped ocean version to ^0.18.8


## 0.2.32 (2025-01-29)


### Improvements

- Bumped ocean version to ^0.18.6


## 0.2.31 (2025-01-28)


### Improvements

- Bumped ocean version to ^0.18.5


## 0.2.30 (2025-01-23)


### Improvements

- Bumped ocean version to ^0.18.4


## 0.2.29 (2025-01-22)


### Improvements

- Bumped ocean version to ^0.18.3


## 0.2.28 (2025-01-22)


### Improvements

- Updated mappings to have typed array items


## 0.2.27 (2025-01-22)


### Improvements

- Bumped ocean version to ^0.18.2


## 0.2.26 (2025-01-21)


### Improvements

- Bumped ocean version to ^0.18.1


## 0.2.25 (2025-01-19)


### Improvements

- Bumped ocean version to ^0.18.0


## 0.2.24 (2025-01-16)


### Bug Fixes

- Updated default mapping for Jira Issue to use by removing `""` to prevent `parentIssue` error spam


## 0.2.23 (2025-01-16)


### Improvements

- Bumped ocean version to ^0.17.8


## 0.2.22 (2025-01-15)


### Improvements

- Added rate limit support to avoid failures due to 429 errors


## 0.2.21 (2025-01-15)


### Improvements

- Bumped jinja version to 3.1.5


## 0.2.20 (2025-1-13)


### Improvements

- Added support to sync Jira teams to Port

## 0.2.19 (2025-01-12)


### Improvements

- Bumped ocean version to ^0.17.7


## 0.2.18 (2025-01-08)


### Bug Fixes

- Fixed a bug where webhook processes issues that are not allowed in a user's integration due to JQL filters


## 0.2.17 (2025-01-08)


### Improvements

- Bumped ocean version to ^0.17.6


## 0.2.16 (2025-01-07)


### Features

- Added support for ingesting other fields apart from the default fields (Jira Sprint support)


## 0.2.15 (2025-01-07)


### Improvements

- Bumped ocean version to ^0.17.5


## 0.2.14 (2025-01-02)


### Improvements

- Bumped ocean version to ^0.17.4


## 0.2.13 (2025-01-02)


### Improvements

- Bumped ocean version to ^0.17.3


## 0.2.12 (2024-12-31)


### Improvements

- Bumped ocean version to ^0.17.2


## 0.2.11 (2025-12-30)


### Improvements

- Added title to the configuration properties


## 0.2.10 (2024-12-26)


### Improvements

- Bumped ocean version to ^0.16.1


## 0.2.9 (2024-12-24)


### Improvements

- Bumped ocean version to ^0.16.0


## 0.2.8 (2024-12-24)


### Features

- Added a field to display total issues in a project


## 0.2.7 (2024-12-24)


### Improvements

- Changed issue priority from id to name


## 0.2.6 (2024-12-22)


### Improvements

- Bumped ocean version to ^0.15.3


## 0.2.5 (2024-12-15)


### Improvements

- Bumped ocean version to ^0.15.2


## 0.2.4 (2024-12-15)


### Improvements

- Bumped ocean version to ^0.15.1


## 0.2.3 (2024-12-12)


### Improvements

- Bumped ocean version to ^0.15.0


## 0.2.2 (2024-12-10)


### Improvements

- Bumped ocean version to ^0.14.7


## 0.2.1 (2024-12-05)


### Improvements

- Added support to sync Jira users to Port and created relevant relations to jira issues assignee and reporter


## 0.2.0 (2024-12-04)


### Improvements

- Supporting Bearer token for Oauth2 authentication
- Added OAuth installation specification for Port


## 0.1.105 (2024-12-04)


### Improvements

- Bumped ocean version to ^0.14.6


## 0.1.104 (2024-12-04)


### Improvements

- Bumped ocean version to ^0.14.5


## 0.1.103 (2024-11-25)


### Improvements

- Bumped ocean version to ^0.14.3


## 0.1.102 (2024-11-25)


### Improvements

- Bumped ocean version to ^0.14.2


## 0.1.101 (2024-11-21)


### Improvements

- Bumped ocean version to ^0.14.1


## 0.1.100 (2024-11-12)


### Improvements

- Bumped ocean version to ^0.14.0


## 0.1.99 (2024-11-12)


### Improvements

- Bumped ocean version to ^0.13.1


## 0.1.98 (2024-11-10)


### Improvements

- Bumped ocean version to ^0.13.0


## 0.1.97 (2024-11-10)


### Improvements

- Bumped ocean version to ^0.12.9


## 0.1.96 (2024-11-06)


### Improvements

- Bumped ocean version to ^0.12.8


## 0.1.95 (2024-10-23)


### Improvements

- Bumped ocean version to ^0.12.7


## 0.1.94 (2024-10-22)


### Improvements

- Bumped ocean version to ^0.12.6


## 0.1.93 (2024-10-14)


### Improvements

- Bumped ocean version to ^0.12.4


## 0.1.92 (2024-10-09)


### Improvements

- Bumped ocean version to ^0.12.3


## 0.1.91 (2024-10-08)


### Improvements

- Bumped ocean version to ^0.12.2


## 0.1.90 (2024-10-01)


### Improvements

- Bumped ocean version to ^0.12.1


## 0.1.89 (2024-09-29)


### Improvements

- Bumped ocean version to ^0.11.0


## 0.1.88 (2024-09-22)


### Improvements

- Bumped ocean version to ^0.10.12


## 0.1.87 (2024-09-17)


### Improvements

- Bumped ocean version to ^0.10.11


## 0.1.86 (2024-09-12)


### Improvements

- Bumped ocean version to ^0.10.10 (#1)


## 0.1.85 (2024-09-05)


### Improvements

- Bumped ocean version to ^0.10.9 (#1)


## 0.1.84 (2024-09-04)


### Improvements

- Bumped ocean version to ^0.10.8 (#1)


## 0.1.83 (2024-09-01)


### Improvements

- Bumped ocean version to ^0.10.7 (#1)


## 0.1.82 (2024-08-30)


### Improvements

- Bumped ocean version to ^0.10.5 (#1)


## 0.1.81 (2024-08-28)


### Improvements

- Bumped ocean version to ^0.10.4 (#1)


## 0.1.80 (2024-08-28)


### Improvements

- Bumped ocean version to ^0.10.3 (#1)


## 0.1.79 (2024-08-26)


### Improvements

- Bumped ocean version to ^0.10.2 (#1)


## 0.1.78 (2024-08-26)


### Improvements

- Bumped ocean version to ^0.10.1 (#1)


## 0.1.77 (2024-08-22)


### Improvements

- Bumped ocean version to ^0.10.0 (#1)


## 0.1.76 (2024-08-20)


### Improvements

- Bumped ocean version to ^0.9.14 (#1)


## 0.1.75 (2024-08-13)


### Improvements

- Bumped ocean version to ^0.9.13 (#1)


## 0.1.74 (2024-08-11)


### Improvements

- Bumped ocean version to ^0.9.12 (#1)


## 0.1.73 (2024-08-05)


### Improvements

- Updated the JQL filter used in the default configuration mapping to also ingest Jira issues that were opened or updated in the past week
- Updated the default mapping for the `issue` kind
- Updated the default blueprints and their properties


## 0.1.72 (2024-08-05)


### Improvements

- Bumped ocean version to ^0.9.11 (#1)


## 0.1.71 (2024-08-04)


### Improvements

- Bumped ocean version to ^0.9.10 (#1)


## 0.1.70 (2024-08-01)


### Improvements

- Added target='blank' attribute to links in config and secrets description to make them open in new tab


## 0.1.69 (2024-07-31)


### Improvements

- Upgraded integration dependencies (#1)


## 0.1.68 (2024-07-31)


### Improvements

- Bumped ocean version to ^0.9.7 (#1)


## 0.1.67 (2024-07-31)


### Improvements

- Bumped ocean version to ^0.9.6 (#1)


## 0.1.66 (2024-07-24)


### Improvements

- Bumped ocean version to ^0.9.5


## 0.1.65 (2024-07-16)


### Improvements

- Changed description of atlassianUserToken configuration


## 0.1.64 (2024-07-10)


### Improvements

- Bumped ocean version to ^0.9.4 (#1)


## 0.1.63 (2024-07-09)


### Improvements

- Bumped ocean version to ^0.9.3 (#1)


## 0.1.62 (2024-07-07)


### Improvements

- Bumped ocean version to ^0.9.2 (#1)


## 0.1.61 (2024-06-23)


###  Improvements

- Bumped ocean version to ^0.9.1 (#1)


## 0.1.60 (2024-06-19)


###  Improvements

- Bumped ocean version to ^0.9.0 (#1)


## 0.1.59 (2024-06-16)


###  Improvements

- Bumped ocean version to ^0.8.0 (#1)


## 0.1.58 (2024-06-13)


###  Improvements

- Bumped ocean version to ^0.7.1 (#1)


## 0.1.57 (2024-06-13)


###  Improvements

- Bumped ocean version to ^0.7.0 (#1)


## 0.1.56 (2024-06-10)


###  Improvements

- Bumped ocean version to ^0.6.0 (#1)


## 0.1.55 (2024-06-05)


###  Improvements

- Bumped ocean version to ^0.5.27 (#1)


## 0.1.54 (2024-06-03)


###  Improvements

- Bumped ocean version to ^0.5.25 (#1)


## 0.1.53 (2024-06-02)


###  Improvements

- Bumped ocean version to ^0.5.24 (#1)


## 0.1.52 (2024-05-30)


###  Improvements

- Updated the JQL filter used in the default configuration mapping to not ingest Jira issues of the `done` statusCategory
- Updated the default mapping for the `issue` kind


## 0.1.51 (2024-05-30)


###  Improvements

- Bumped ocean version to ^0.5.23 (#1)
- Updated the base image used in the Dockerfile that is created during integration scaffolding from `python:3.11-slim-buster` to `python:3.11-slim-bookworm`


## 0.1.50 (2024-05-29)


###  Improvements

- Bumped ocean version to ^0.5.22 (#1)


## 0.1.49 (2024-05-26)


###  Improvements

- Bumped ocean version to ^0.5.21 (#1)


## 0.1.48 (2024-05-26)


###  Improvements

- Bumped ocean version to ^0.5.20 (#1)
- Removed the config.yaml file due to unused overrides


## 0.1.47 (2024-05-16)


###  Improvements

- Bumped ocean version to ^0.5.19 (#1)


## 0.1.46 (2024-05-12)


###  Improvements

- Bumped ocean version to ^0.5.18 (#1)


## 0.1.45 (2024-05-01)


###  Improvements

- Bumped ocean version to ^0.5.17 (#1)


## 0.1.44 (2024-05-01)


###  Improvements

- Bumped ocean version to ^0.5.16 (#1)


## 0.1.43 (2024-04-30)


###  Improvements

- Bumped ocean version to ^0.5.15 (#1)


## 0.1.42 (2024-04-24)


###  Improvements

- Bumped ocean version to ^0.5.14 (#1)


## 0.1.41 (2024-04-17)


### Improvements

- Bumped ocean version to ^0.5.12 (#1)


## 0.1.40 (2024-04-11)


### Improvements

- Bumped ocean version to ^0.5.11 (#1)


## 0.1.39 (2024-04-10)


### Improvements

- Bumped ocean version to ^0.5.10 (#1)


## 0.1.38 (2024-04-01)


### Improvements

- Bumped ocean version to ^0.5.9 (#1)


## 0.1.37 (2024-03-28)


### Improvements

- Bumped ocean version to ^0.5.8 (#1)


## 0.1.36 (2024-03-25)


### Improvements

- Updated default blueprints and config mapping to include issue labels (port-7311)


## 0.1.35 (2024-03-20)


### Improvements

- Bumped ocean version to ^0.5.7 (#1)


## 0.1.34 (2024-03-17)


### Improvements

- Bumped ocean version to ^0.5.6 (#1)


## 0.1.33 (2024-03-06)


### Improvements

- Bumped ocean version to ^0.5.5 (#1)


## 0.1.32 (2024-03-03)


### Improvements

- Bumped ocean version to ^0.5.4 (#1)


## 0.1.31 (2024-03-03)


### Improvements

- Bumped ocean version to ^0.5.3 (#1)


## 0.1.30 (2024-02-21)


### Improvements

- Bumped ocean version to ^0.5.2 (#1)


## 0.1.29 (2024-02-20)


### Improvements

- Bumped ocean version to ^0.5.1 (#1)


## 0.1.28 (2024-02-18)


### Improvements

- Bumped ocean version to ^0.5.0 (#1)


## 0.1.27 (2024-01-23)


### Improvements

- Bumped ocean version to ^0.4.17 (#1)


## 0.1.26 (2024-01-11)


### Improvements

- Bumped ocean version to ^0.4.16 (#1)


## 0.1.25 (2024-01-07)


### Improvements

- Bumped ocean version to ^0.4.15 (#1)


## 0.1.24 (2024-01-07)


### Improvements

- Bumped ocean version to ^0.4.14 (#1)


## 0.1.23 (2024-01-01)


### Improvements

- Bumped ocean version to ^0.4.13 (#1)


## 0.1.22 (2023-12-25)


### Improvements

- Fix stale relation identifiers in default blueprints (port-5799)


## 0.1.21 (2023-12-24)


### Improvements

- Updated default blueprints and config mapping to include integration name as blueprint identifier prefix
- Bumped ocean version to ^0.4.12 (#1)


## 0.1.20 (2023-12-21)


### Improvements

- Bumped ocean version to ^0.4.11 (#1)


## 0.1.19 (2023-12-21)


### Improvements

- Bumped ocean version to ^0.4.10 (#1)


## 0.1.18 (2023-12-20)


### Improvements

- Updated authentication method to use built-in basic auth function
- Added warning message when 0 issues or projects are queried from the Jira API


## 0.1.17 (2023-12-18)


### Improvements

- Updated the Jira issue blueprint by adding entity properties including created datetime, updated datetime and priority (#17)


## 0.1.16 (2023-12-14)


### Improvements

- Bumped ocean version to ^0.4.8 (#1)


## 0.1.15 (2023-12-05)


### Improvements

- Bumped ocean version to ^0.4.7 (#1)


## 0.1.14 (2023-12-04)


### Improvements

- Bumped ocean version to ^0.4.6 (#1)


## 0.1.13 (2023-11-30)


### Improvements

- Bumped ocean version to ^0.4.5 (#1)
- Changed http client default timeout to 30 seconds


## 0.1.12 (2023-11-29)


### Improvements

- Bumped ocean version to ^0.4.4 (#1)
- Changed the httpx client to be the ocean's client for better connection error handling and request retries


## 0.1.11 (2023-11-21)


### Improvements

- Bumped ocean version to ^0.4.3 (#1)


## 0.1.10 (2023-11-08)


### Improvements

- Bumped ocean version to ^0.4.2 (#1)


## 0.1.9 (2023-11-03)


### Improvements

- Bumped ocean version to ^0.4.1 (#1)


## 0.1.8 (2023-11-01)


### Improvements

- Bumped ocean version to ^0.4.0 and handle ONCE event listener (#1)


## 0.1.7 (2023-10-30)


### Improvements

- Fixed the default mapping to exclude issues with status `Done` (#1)


## 0.1.6 (2023-10-29)


### Improvements

- Bumped ocean version to 0.3.2 (#1)


## 0.1.5 (2023-09-27)


### Improvements

- Bumped ocean to version 0.3.1 (#1)


## 0.1.4 (2023-09-13)


### Improvements

- Bumped ocean to 0.3.0 (#1)


## 0.1.3 (2023-08-29)


### Improvements

- Changed the app_host to not be required for the installation (PORT-4527)
- Bumped Ocean to 0.2.3 (#1)


## 0.1.2 (2023-08-11)


### Improvements

- Optimized dockerfile to produce smaller images (PORT-4485)


## 0.1.1 (2023-08-11)


### Improvements

- Upgraded ocean to version 0.2.2


## 0.1.0 (2023-08-10)


### Features

- Added Jira integration with support for projects and issues (PORT-4410)
