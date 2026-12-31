# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.13.1 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.13.0 (2026-12-31)


### Features

- Added incremental resync for the schedules, services and escalation_policies kinds. Each run reads the audit trail since the last run and re-fetches only the resources that were created or updated, with the on-call users and analytics recomputed for the edited services and policies, failing the run when the audit trail cannot be read (for example when the token lacks the audit_records.read scope or the plan has no Audit Trail), so the cursor does not advance past changes it never saw, and listing everything only when the window is too large for the audit trail. The on-call users and analytics of unchanged services and policies refresh on the next full resync


## 0.12.0 (2026-12-31)


### Improvements

- Aligned the default blueprints and mapping with the defaults Port creates when it sets up the integration, so new installations start with the same data model. Added the incident assignee and on-call user relations, along with incident resolution fields


## 0.11.1 (2026-12-30)


### Bug Fixes

- Fixed the incidents incremental resync treating an empty answer from the log entries endpoint as "no incidents changed", which advanced the cursor and skipped those changes. The run now lists every incident instead, as it does when the endpoint cannot be read


## 0.11.0 (2026-12-30)


### Features

- Added incremental resync for the incidents kind. Each run reads the account's log entries since the last run and re-fetches only the incidents that changed, falling back to listing every incident when the change feed cannot be read


## 0.10.23 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.10.22 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.10.21 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.10.20 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.10.19 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.10.18 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.10.17 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.10.16 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.10.15 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.10.14 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.10.13 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.10.12 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.10.11 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.10.10 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.10.9 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.10.8 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.10.7 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.10.6 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.10.5 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.10.4 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.10.3 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.10.2 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.10.1 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.10.0 (2026-12-08)


### Features

- Added test connection (probe) support, verifying the PagerDuty token and read access for each resource kind (#7019610)


## 0.9.8 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.9.7 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.9.6 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.9.5 (2026-11-30)


### Improvements

- Self-service action inputs now extend Ocean core AbstractActionInput for consistent validation errors.


## 0.9.4 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.9.3 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.9.2 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.9.1 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.9.0 (2026-11-25)


### Features

- Wire PagerDuty into the centralized rate limiter. The per-minute quota is one Redis pool and admission runs before each retry. The analytics daily quota stays on the local limiter and still raises instead of sleeping until the reset. The local limiter stays as the fallback.


## 0.8.56 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.8.55 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.8.54 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.8.53 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.8.52 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.8.51 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.8.50 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.8.49 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.8.48 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.8.47 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.8.46 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.8.45 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.8.44 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.8.43 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.8.42 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.8.41 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.8.40 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.8.39 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.8.38 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.8.37 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.8.36 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.8.35 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.8.34 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.8.33 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.8.32 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.8.31 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.8.30 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.8.29 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.8.28 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.8.27 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.8.26 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.8.25 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.8.24 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.8.23 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.8.22 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.8.21 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.8.20 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.8.19 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.8.18 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.8.17 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.8.16 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 0.8.15 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 0.8.14 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 0.8.13 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 0.8.12 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 0.8.11 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 0.8.10 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 0.8.9 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 0.8.8 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 0.8.7 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 0.8.6 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 0.8.5 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 0.8.4 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 0.8.3 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 0.8.2 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 0.8.1 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 0.8.0 (2026-09-09)


### Features

- Added acknowledge_incident and resolve_incident actions for updating PagerDuty incident status


## 0.7.0 (2026-09-07)


### Features

- Added trigger_incident action to create PagerDuty incidents from Port


## 0.6.1 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 0.6.0 (2026-09-07)


### Features

- Added actions processing support for PagerDuty integration


## 0.5.156 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 0.5.155 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 0.5.154 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 0.5.153 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 0.5.152 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 0.5.151 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 0.5.150 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 0.5.149 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 0.5.148 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 0.5.147 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 0.5.146 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 0.5.145 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 0.5.144 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 0.5.143 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 0.5.142 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 0.5.141 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 0.5.140 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 0.5.139 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 0.5.138 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 0.5.137 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 0.5.136 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 0.5.135 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 0.5.134 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 0.5.133 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 0.5.132 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 0.5.131 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 0.5.130 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 0.5.129 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 0.5.128 (2026-08-09)


### Improvements

- Add integration tests for the PagerDuty integration


## 0.5.127 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 0.5.126 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 0.5.125 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 0.5.124 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.5.123 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 0.5.122 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 0.5.121 (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 0.5.120 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 0.5.119 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 0.5.118 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 0.5.117 (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 0.5.116 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 0.5.115 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 0.5.114 (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 0.5.113 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 0.5.112 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 0.5.111 (2026-07-22)


### Improvements

- Use shared Ocean relative time helpers for schedule and on-call lookback selectors and remove local date-range helpers.


## 0.5.110 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 0.5.109 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 0.5.108 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 0.5.107 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 0.5.106 (2026-07-21)


### Improvements

- Upgraded integration dependencies (#1)


## 0.5.105 (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 0.5.104 (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


## 0.5.103 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.3


## 0.5.102 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.2


## 0.5.101 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.1


## 0.5.100 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.45.0


## 0.5.99 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.44.14


## 0.5.98 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.13


## 0.5.97 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.12


## 0.5.96 (2026-07-13)


### Improvements

- Bumped ocean version to ^0.44.11


## 0.5.95 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.10


## 0.5.94 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.9


## 0.5.93 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.8


## 0.5.92 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.7


## 0.5.91 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.6


## 0.5.90 (2026-07-02)


### Improvements

- Bumped ocean version to ^0.44.5


## 0.5.89 (2026-06-30)


### Improvements

- Bumped ocean version to ^0.44.4


## 0.5.88 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.3


## 0.5.87 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.2


## 0.5.86 (2026-06-25)


### Improvements

- Bumped ocean version to ^0.44.1


## 0.5.85 (2026-06-25)


### Improvements

- All Pydantic imports modified to v1 in order to allow for gradual migration to v2


## 0.5.84 (2026-06-22)


### Improvements

- Bumped ocean version to ^0.43.19


## 0.5.83 (2026-06-15)


### Improvements

- Bumped ocean version to ^0.43.18


## 0.5.82 (2026-06-11)


### Improvements

- Bumped ocean version to ^0.43.17


## 0.5.81 (2026-06-09)


### Improvements

- Bumped ocean version to ^0.43.16


## 0.5.80 (2026-06-07)


### Improvements

- Bumped ocean version to ^0.43.15


## 0.5.79 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.14


## 0.5.78 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.13


## 0.5.77 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.12


## 0.5.76 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.11


## 0.5.75 (2026-06-01)


### Improvements

- Bumped ocean version to ^0.43.10


## 0.5.74 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.9


## 0.5.73 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.8


## 0.5.72 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.7


## 0.5.71 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.6


## 0.5.70 (2026-05-29)


### Improvements

- Bumped ocean version to ^0.43.4


## 0.5.69 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.3


## 0.5.68 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.2


## 0.5.67 (2026-05-26)


### Improvements

- Bumped ocean version to ^0.43.1


## 0.5.66 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.43.0


## 0.5.65 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.11


## 0.5.64 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.10


## 0.5.63 (2026-05-24)


### Improvements

- Bumped ocean version to ^0.42.9


## 0.5.62 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.8


## 0.5.61 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.7


## 0.5.60 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.6


## 0.5.59 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.5


## 0.5.58 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.4


## 0.5.57 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.3


## 0.5.56 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.2


## 0.5.55 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.1


## 0.5.54 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.0


## 0.5.53 (2026-05-13)


### Improvements

- Bumped ocean version to ^0.41.9


## 0.5.52 (2026-05-12)


### Improvements

- Bumped ocean version to ^0.41.8


## 0.5.51 (2026-05-07)


### Improvements

- Bumped ocean version to ^0.41.7


## 0.5.50 (2026-05-05)


### Bug Fixes

- Respect PagerDuty `daily-ratelimit-*` headers on analytics endpoints to halt resync analytics calls once the daily quota is reached, avoiding repeated 429s and dropped enrichment.


## 0.5.49 (2026-04-30)


### Improvements

- Bumped ocean version to ^0.41.6


## 0.5.48 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.5.47 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.5.46 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.4


## 0.5.45 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.3


## 0.5.44 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.2


## 0.5.43 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.1


## 0.5.42 (2026-04-20)


### Improvements

- Bumped ocean version to ^0.41.0


## 0.5.41 (2026-04-17)


### Bug Fixes

- Correct Pagerduty schedule options


## 0.5.40 (2026-04-17)


### Improvements

- Add static examples for Pagerduty


## 0.5.39 (2026-04-16)


### Improvements

- Bumped ocean version to ^0.40.7


## 0.5.38 (2026-04-15)


### Improvements

- Bumped ocean version to ^0.40.6


## 0.5.37 (2026-04-12)


### Improvements

- Bumped ocean version to ^0.40.5


## 0.5.36 (2026-04-09)


### Improvements

- Bumped ocean version to ^0.40.4


## 0.5.35 (2026-04-08)


### Improvements

- Bumped ocean version to ^0.40.3


## 0.5.34 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.2


## 0.5.33 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.1


## 0.5.32 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.0


## 0.5.31 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.39.1


## 0.5.30 (2026-04-05)


### Improvements

- Bumped ocean version to ^0.39.0


## 0.5.29 (2026-03-30)


### Improvements

- Bumped ocean version to ^0.38.27


## 0.5.28 (2026-03-25)


### Improvements

- Bumped ocean version to ^0.38.24


## 0.5.27 (2026-03-24)


### Improvements

- Bumped ocean version to ^0.38.23


## 0.5.26 (2026-03-22)


### Improvements

- Bumped ocean version to ^0.38.22


## 0.5.25 (2026-03-19)


### Improvements

- Bumped ocean version to ^0.38.21


## 0.5.24 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.20


## 0.5.23 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.19


## 0.5.22 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.18


## 0.5.21 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.17


## 0.5.20 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.16


## 0.5.19 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.14


## 0.5.18 (2026-03-12)


### Improvements

- Bumped ocean version to ^0.38.12


## 0.5.17 (2026-03-11)


### Improvements

- Bumped ocean version to ^0.38.11


## 0.5.16 (2026-03-10)


### Improvements

- Bumped ocean version to ^0.38.10


## 0.5.15 (2026-03-09)


### Improvements

- Bumped ocean version to ^0.38.9


## 0.5.14 (2026-03-08)


### Improvements

- Bumped ocean version to ^0.38.7


## 0.5.13 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.6


## 0.5.12 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.5


## 0.5.11 (2026-03-02)


### Improvements

- Bumped ocean version to ^0.38.4


## 0.5.10 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.3


## 0.5.9 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.2


## 0.5.8 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.1


## 0.5.7 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.0


## 0.5.6 (2026-02-25)


### Improvements

- Bumped ocean version to ^0.37.3


## 0.5.5 (2026-02-24)


### Improvements

- Bumped ocean version to ^0.37.2


## 0.5.4 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.1


## 0.5.3 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.0


## 0.5.2 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.36.0


## 0.5.1 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.35.8


## 0.5.0 (2026-02-15)


### Features

- Added support for custom fields on services and incidents via the `includeCustomFields` selector option.


## 0.4.49 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.7


## 0.4.48 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.6


## 0.4.47 (2026-02-12)


### Improvements

- Bumped ocean version to ^0.35.5


## 0.4.46 (2026-02-02)


### Bug Fixes

- Raised proactive PagerDuty rate limit threshold from 1 to 90% to prevent 429 errors when processing large datasets with concurrency.


## 0.4.45 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.4


## 0.4.44 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.3


## 0.4.43 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.1


## 0.4.42 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.0


## 0.4.41 (2026-01-29)


### Improvements

- Bumped ocean version to ^0.34.0


## 0.4.40 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.1


## 0.4.39 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.0


## 0.4.38 (2026-01-26)


### Improvements

- Bumped ocean version to ^0.32.17


## 0.4.37 (2026-01-22)


### Improvements

- Bumped ocean version to ^0.32.16


## 0.4.36 (2026-01-21)


### Improvements

- Bumped ocean version to ^0.32.15


## 0.4.35 (2026-01-20)


### Improvements

- Bumped ocean version to ^0.32.14


## 0.4.34 (2026-01-19)


### Improvements

- Improved pagination handling to avoid PagerDuty's API resource limit, preventing potential errors.


## 0.4.33 (2026-01-16)


### Improvements

- Bumped ocean version to ^0.32.13


## 0.4.32 (2026-01-15)


### Improvements

- Bumped ocean version to ^0.32.12


## 0.4.31 (2026-01-14)


### Improvements

- Bumped ocean version to ^0.32.11


## 0.4.30 (2026-01-11)


### Improvements

- Bumped ocean version to ^0.32.10


## 0.4.29 (2025-12-28)


### Improvements

- Add support for time_zone API parameter in the Schedules kind


## 0.4.28 (2025-12-24)


### Improvements

- Bumped ocean version to ^0.32.9


## 0.4.27 (2025-12-23)


### Improvements

- Bumped ocean version to ^0.32.8


## 0.4.26 (2025-12-22)


### Improvements

- Bumped ocean version to ^0.32.7


## 0.4.25 (2025-12-18)


### Improvements

- Bumped ocean version to ^0.32.5


## 0.4.24 (2025-12-16)


### Improvements

- Bumped ocean version to ^0.32.4


## 0.4.23 (2025-12-15)


### Improvements

- Bumped ocean version to ^0.32.3


## 0.4.22 (2025-12-14)


### Improvements

- Bumped ocean version to ^0.32.2


## 0.4.21 (2025-12-14)


### Improvements

- Support dynamic since & until in selector params


## 0.4.20 (2025-12-11)


### Improvements

- Support since & until in selector params for schedule kind


## 0.4.19 (2025-12-10)


### Improvements

- Bumped ocean version to ^0.32.1


## 0.4.18 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.32.0


## 0.4.17 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.7


## 0.4.16 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.6


## 0.4.15 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.4


## 0.4.14 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.3


## 0.4.13 (2025-12-07)


### Improvements

- Bumped ocean version to ^0.31.2


## 0.4.12 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.1


## 0.4.11 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.0


## 0.4.10 (2025-12-03)


### Improvements

- Bumped ocean version to ^0.30.7


## 0.4.9 (2025-12-01)


### Improvements

- Bumped ocean version to ^0.30.6


## 0.4.8 (2025-11-27)


### Improvements

- Bumped ocean version to ^0.30.5


## 0.4.7 (2025-11-26)


### Improvements

- Bumped ocean version to ^0.30.4


## 0.4.6 (2025-11-25)


### Improvements

- Bumped ocean version to ^0.30.3


## 0.4.5 (2025-11-24)


### Improvements

- Bumped ocean version to ^0.30.2


## 0.4.4 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.1


## 0.4.3 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.0


## 0.4.2 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.29.10


## 0.4.1 (2025-11-20)


### Improvements

- Bumped ocean version to ^0.29.9


## 0.4.0 (2025-11-19)


### Improvements

- Added PagerDuty API rate limiter and integrated it into the client to comply with rate limits and improve reliability.
- Improved incidents webhook processor behavior.


## 0.3.98 (2025-11-19)


### Improvements

- Bumped ocean version to ^0.29.8


## 0.3.97 (2025-11-18)


### Improvements

- Bumped ocean version to ^0.29.7


## 0.3.96 (2025-11-17)


### Improvements

- Bumped ocean version to ^0.29.6


## 0.3.95 (2025-11-11)


### Improvements

- Retries on 500 status from pagerduty api


## 0.3.94 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.5


## 0.3.93 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.4


## 0.3.92 (2025-11-09)


### Improvements

- Bumped starlette version to 0.49.3


## 0.3.91 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.3


## 0.3.90 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.2


## 0.3.89 (2025-11-06)


### Improvements

- Bumped ocean version to ^0.29.1


## 0.3.88 (2025-11-04)


### Improvements

- Bumped ocean version to ^0.29.0


## 0.3.87 (2025-11-02)


### Improvements

- Bumped ocean version to ^0.28.19


## 0.3.86 (2025-10-27)


### Improvements

- Bumped ocean version to ^0.28.18


## 0.3.85 (2025-10-26)


### Improvements

- Bumped ocean version to ^0.28.17


## 0.3.84 (2025-10-21)


### Improvements

- Bumped ocean version to ^0.28.16


## 0.3.83 (2025-10-20)


### Improvements

- Bumped ocean version to ^0.28.15


## 0.3.82 (2025-10-15)


### Improvements

- Bumped ocean version to ^0.28.14


## 0.3.81 (2025-09-30)


### Improvements

- Bumped ocean version to ^0.28.12


## 0.3.80 (2025-09-28)


### Improvements

- Bumped ocean version to ^0.28.11


## 0.3.79 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.9


## 0.3.78 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.8


## 0.3.77 (2025-09-22)


### Improvements

- Added recommendedInstallationMethod: Saas to integration spec - enables showing a recommended option for the installation method in the dropdown on the frontend when installing a new data source


## 0.3.76 (2025-09-17)


### Improvements

- Bumped ocean version to ^0.28.7


## 0.3.75 (2025-09-16)


### Improvements

- Bumped ocean version to ^0.28.5


## 0.3.74 (2025-09-10)


### Improvements

- Bumped ocean version to ^0.28.4


## 0.3.73 (2025-09-08)


### Improvements

- Bumped ocean version to ^0.28.3


## 0.3.72 (2025-08-28)


### Improvements

- Bumped ocean version to ^0.28.2


## 0.3.71 (2025-08-27)


### Improvements

- Bumped ocean version to ^0.28.1


## 0.3.70 (2025-08-25)


### Improvements

- Bumped ocean version to ^0.28.0


## 0.3.69 (2025-08-24)


### Improvements

- Bumped ocean version to ^0.27.10


## 0.3.68 (2025-08-20)


### Improvements

- Bumped ocean version to ^0.27.9


## 0.3.67 (2025-08-18)


### Improvements

- Bumped ocean version to ^0.27.8


## 0.3.66 (2025-08-17)


### Improvements

- Bumped ocean version to ^0.27.7


## 0.3.65 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.6


## 0.3.64 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.5


## 0.3.63 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.3


## 0.3.62 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.2


## 0.3.61 (2025-08-07)


### Improvements

- Bumped ocean version to ^0.27.1


## 0.3.60 (2025-08-05)


### Improvements

- Bumped ocean version to ^0.27.0


## 0.3.59 (2025-08-04)


### Improvements

- Bumped ocean version to ^0.26.3


## 0.3.58 (2025-08-03)


### Improvements

- Added explicit query params for tabs selection on intallationDocs


## 0.3.57 (2025-08-03)


### Improvements

- Bumped ocean version to ^0.26.2


## 0.3.56 (2025-08-03)


### Improvements

- Aligned installationDocs param with convensions


## 0.3.55 (2025-07-30)


### Improvements

- Added anchors to PagerDuty installation methods


## 0.3.54 (2025-07-27)


### Bug Fixes

- Removed docs from PagerDuty OAuth installationDocs


## 0.3.53 (2025-07-27)


### Bug Fixes

- Restructured changed specs installationDocs param


## 0.3.52 (2025-07-27)


### Improvements

- Added support for installationDocs param for feature embed docs in installation


## 0.3.51 (2025-07-20)


### Improvements

- Bumped ocean version to ^0.26.1


## 0.3.50 (2025-07-16)


### Improvements

- Bumped ocean version to ^0.25.5


## 0.3.49 (2025-07-07)


### Improvements

- Bumped ocean version to ^0.25.0


## 0.3.48 (2025-07-02)


### Improvements

- Bumped ocean version to ^0.24.22


## 0.3.47 (2025-06-30)


### Improvements

- Bumped ocean version to ^0.24.21


## 0.3.46 (2025-06-26)


### Improvements

- Bumped ocean version to ^0.24.20


## 0.3.45 (2025-06-25)


### Improvements

- Bumped ocean version to ^0.24.19


## 0.3.44 (2025-06-24)


### Improvements

- Bumped ocean version to ^0.24.18


## 0.3.43 (2025-06-23)


### Improvements

- Bumped ocean version to ^0.24.17


## 0.3.42 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.16


## 0.3.41 (2025-06-22)


### Improvements

- Upgraded integration requests dependency (#1)


## 0.3.40 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.15


## 0.3.39 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.3.38 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.3.37 (2025-06-16)


### Improvements

- Bumped ocean version to ^0.24.11


## 0.3.36 (2025-06-15)


### Improvements

- Bumped ocean version to ^0.24.10


## 0.3.35 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.8


## 0.3.34 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.7


## 0.3.33 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.6


## 0.3.32 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.5


## 0.3.31 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.4


## 0.3.30 (2025-06-08)


### Improvements

- Bumped ocean version to ^0.24.3


## 0.3.29 (2025-06-04)


### Improvements

- Bumped ocean version to ^0.24.2


## 0.3.28 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.1


## 0.3.27 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.0


## 0.3.26 (2025-06-01)


### Improvements

- Bumped ocean version to ^0.23.5


## 0.3.25 (2025-05-29)


### Improvements

- Bumped ocean version to ^0.23.4


## 0.3.24 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.3


## 0.3.23 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.2


## 0.3.22 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.1


## 0.3.21 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.0


## 0.3.20 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.12


## 0.3.19 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.11


## 0.3.18 (2025-05-20)


### Improvements

- Bumped ocean version to ^0.22.10


## 0.3.17 (2025-05-19)


### Improvements

- Bumped ocean version to ^0.22.9


## 0.3.16 (2025-05-15)


### Improvements

- Bumped ocean version to ^0.22.8


## 0.3.15 (2025-05-12)


### Improvements

- Bumped ocean version to ^0.22.7


## 0.3.14 (2025-05-06)


### Improvements

- Bumped ocean version to ^0.22.6


## 0.3.13 (2025-04-27)


### Bug Fixes

- Removed httpx dependency to resolve h11 vulnerability


## 0.3.12 (2025-04-27)


### Bug Fixes

- Resolved "h11 accepts some malformed Chunked-Encoding bodies" h11 vulnerability


### Improvements

- Bumped ocean version to ^0.22.5


## 0.3.11 (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.4


## 0.3.10 (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.3


## 0.3.9 (2025-04-09)


### Bug Fixes

- Introduced retry mechanism for the services webhook process when ingesting service data from PagerDuty.


## 0.3.8 (2025-04-07)


### Improvements

- Bumped ocean version to ^0.22.2


## 0.3.7 (2025-04-03)


### Improvements

- Bumped ocean version to ^0.22.1


## 0.3.6 (2025-03-24)


### Improvements

- Bumped ocean version to ^0.22.0


## 0.3.5 (2025-03-21)


### Bug Fixes

- Fixed URL validation by changing apiUrl and appHost configuration types from string to url


## 0.3.4 (2025-03-13)


### Improvements

- Bumped ocean version to ^0.21.5


## 0.3.3 (2025-03-12)


### Improvements

- Bumped ocean version to ^0.21.4


## 0.3.2 (2025-03-10)


### Improvements

- Bumped ocean version to ^0.21.3


## 0.3.1 (2025-03-09)


### Improvements

- Bumped ocean version to ^0.21.1


## 0.3.0 (2025-03-06)


### Improvements

- Added live event webhook processors to incidents and services, which replaces the former direct router function.
- Aded OAuthClient dependency to load secrets while ongoing integration run
- QOL name changes and code placements


## 0.2.31 (2025-03-03)


### Improvements

- Bumped ocean version to ^0.21.0


## 0.2.30 (2025-02-26)


### Improvements

- Bumped ocean version to ^0.20.4


## 0.2.29 (2025-02-25)


### Improvements

- Bumped ocean version to ^0.20.4


## 0.2.28 (2025-02-24)


### Improvements

- Bumped ocean version to ^0.20.3


## 0.2.27 (2025-02-23)


### Improvements

- Bumped ocean version to ^0.20.2


## 0.2.26 (2025-02-23)


### Improvements

- Bumped ocean version to ^0.20.1


## 0.2.25 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.20.0


## 0.2.24 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.3


## 0.2.23 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.2


## 0.2.22 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.1


## 0.2.21 (2025-02-14)


### Bug Fixes

- Fixed rate limiting by changing analytics fetch from per-incident API calls to service-based batch retrieval

### Improvements

- Added cursor-based pagination for analytics batch retrieval


## 0.2.20 (2025-02-13)


### Improvements

- Bumped cryptography version to ^44.0.1


## 0.2.19 (2025-02-09)


### Improvements

- Bumped ocean version to ^0.18.9


## 0.2.18 (2025-02-04)


### Improvements

- Bumped ocean version to ^0.18.8


## 0.2.17 (2025-01-29)


### Improvements

- Bumped ocean version to ^0.18.6


## 0.2.16 (2025-01-28)


### Improvements

- Bumped ocean version to ^0.18.5


## 0.2.15 (2025-01-23)


### Improvements

- Bumped ocean version to ^0.18.4


## 0.2.14 (2025-01-22)


### Improvements

- Bumped ocean version to ^0.18.3


## 0.2.13 (2025-01-22)


### Improvements

- Updated mappings to have typed array items


## 0.2.12 (2025-01-22)


### Improvements

- Bumped ocean version to ^0.18.2


## 0.2.11 (2025-01-21)


### Improvements

- Bumped ocean version to ^0.18.1


## 0.2.10 (2025-01-19)


### Improvements

- Bumped ocean version to ^0.18.0


## 0.2.9 (2025-01-16)


### Improvements

- Bumped ocean version to ^0.17.8


## 0.2.8 (2025-01-15)


### Improvements

- Bumped jinja version to 3.1.5


## 0.2.7 (2025-01-12)


### Improvements

- Bumped ocean version to ^0.17.7


## 0.2.6 (2025-01-08)


### Improvements

- Bumped ocean version to ^0.17.6


## 0.2.5 (2025-01-07)


### Improvements

- Bumped ocean version to ^0.17.5


## 0.2.4 (2025-01-02)


### Improvements

- Bumped ocean version to ^0.17.4


## 0.2.3 (2025-01-02)


### Improvements

- Bumped ocean version to ^0.17.3


## 0.2.2 (2024-12-31)


### Improvements

- Bumped ocean version to ^0.17.2


## 0.2.1 (2024-12-30)


### Bug Fixes

- Fixed apiUrl typo in spec


## 0.2.0 (2024-12-30)


### Improvements

- Added support for OAuth2.0 token
- Added OAuth installation specification for Port


## 0.1.132 (2026-12-30)


### Improvements

- Added title to the configuration properties


## 0.1.131 (2024-12-26)


### Improvements

- Bumped ocean version to ^0.16.1


## 0.1.130 (2024-12-24)


### Improvements

- Bumped ocean version to ^0.16.0


## 0.1.129 (2024-12-22)


### Improvements

- Bumped ocean version to ^0.15.3


## 0.1.128 (2024-12-15)


### Improvements

- Bumped ocean version to ^0.15.2


## 0.1.127 (2024-12-15)


### Improvements

- Bumped ocean version to ^0.15.1


## 0.1.126 (2024-12-12)


### Improvements

- Bumped ocean version to ^0.15.0


## 0.1.125 (2024-12-10)


### Improvements

- Improved on the way the integration fetches service analytics by making an aggregate API call instead of fetching the analytics iteratively per service


## 0.1.124 (2024-12-10)


### Improvements

- Bumped ocean version to ^0.14.7


## 0.1.123 (2024-12-04)


### Improvements

- Bumped ocean version to ^0.14.6


## 0.1.122 (2024-12-04)


### Improvements

- Bumped ocean version to ^0.14.5


## 0.1.121 (2024-11-25)


### Improvements

- Improved on the integration default resources for PagerDuty incidents kind
- Added blueprint and mapping for PagerDuty users
- Added logs to track the HTTP requests made to PagerDuty API
- Added a generic resync event handler to allow the integration to bring any valid resource from PagerDuty


## 0.1.120 (2024-11-25)


### Improvements

- Bumped ocean version to ^0.14.3


## 0.1.119 (2024-11-25)


### Improvements

- Bumped ocean version to ^0.14.2


## 0.1.118 (2024-11-21)


### Improvements

- Added a mechanism to control concurrency and rate limit using semaphores (0.1.118)


## 0.1.117 (2024-11-21)


### Improvements

- Bumped ocean version to ^0.14.1


## 0.1.116 (2024-11-18)


### Improvements

- Updated the incident url mapping to use html_url instead of the api url. (0.1.116)


## 0.1.115 (2024-11-12)


### Improvements

- Bumped ocean version to ^0.14.0


## 0.1.114 (2024-11-12)


### Improvements

- Bumped ocean version to ^0.13.1


## 0.1.113 (2024-11-10)


### Improvements

- Bumped ocean version to ^0.13.0


## 0.1.112 (2024-11-10)


### Improvements

- Bumped ocean version to ^0.12.9


## 0.1.111 (2024-11-06)


### Improvements

- Bumped ocean version to ^0.12.8


## 0.1.110 (2024-10-23)


### Improvements

- Bumped ocean version to ^0.12.7


## 0.1.109 (2024-10-22)


### Improvements

- Bumped ocean version to ^0.12.6


## 0.1.108 (2024-10-14)


### Improvements

- Bumped ocean version to ^0.12.4


## 0.1.107 (2024-10-09)


### Improvements

- Bumped ocean version to ^0.12.3


## 0.1.106 (2024-10-08)


### Improvements

- Bumped ocean version to ^0.12.2


## 0.1.105 (2024-10-01)


### Improvements

- Bumped ocean version to ^0.12.1


## 0.1.104 (2024-09-29)


### Improvements

- Bumped ocean version to ^0.11.0


## 0.1.103 (2024-09-22)


### Improvements

- Bumped ocean version to ^0.10.12


## 0.1.102 (2024-09-17)


### Improvements

- Bumped ocean version to ^0.10.11


## 0.1.101 (2024-09-12)


### Improvements

- Bumped ocean version to ^0.10.10 (#1)


## 0.1.100 (2024-09-05)


### Improvements

- Bumped ocean version to ^0.10.9 (#1)


## 0.1.99 (2024-09-04)


### Improvements

- Bumped ocean version to ^0.10.8 (#1)


## 0.1.98 (2024-09-01)


### Improvements

- Bumped ocean version to ^0.10.7 (#1)


## 0.1.97 (2024-08-30)


### Improvements

- Bumped ocean version to ^0.10.5 (#1)


## 0.1.96 (2024-08-28)


### Improvements

- Bumped ocean version to ^0.10.4 (#1)


## 0.1.95 (2024-08-28)


### Improvements

- Bumped ocean version to ^0.10.3 (#1)


## 0.1.94 (2024-08-26)


### Improvements

- Bumped ocean version to ^0.10.2 (#1)


## 0.1.93 (2024-08-26)


### Improvements

- Bumped ocean version to ^0.10.1 (#1)


## 0.1.92 (2024-08-22)


### Improvements

- Bumped ocean version to ^0.10.0 (#1)


## 0.1.91 (2024-08-20)


### Improvements

- Bumped ocean version to ^0.9.14 (#1)


## 0.1.90 (2024-08-15)


### Improvements

- Change PagerDuty `created_at` property title from "Create At" to "Created At"


## 0.1.89 (2024-08-13)


### Improvements

- Bumped ocean version to ^0.9.13 (#1)


## 0.1.88 (2024-08-11)


### Improvements

- Bumped ocean version to ^0.9.12 (#1)


## 0.1.87 (2024-08-05)


### Bug Fixes

- Fixed incident assignees mapping to get email from the user object (#1)
- Fixed incident default relation to service to one-to-one relation instead of many (#2)


## 0.1.86 (2024-08-05)


### Improvements

- Bumped ocean version to ^0.9.11 (#1)


## 0.1.85 (2024-08-04)


### Improvements

- Bumped ocean version to ^0.9.10 (#1)


## 0.1.84 (2024-08-01)


### Improvements

- Added _target='blank' attribute to html links in the spec.yaml file to open a new browser tab instead of the current browser


## 0.1.83 (2024-07-31)


### Improvements

- Upgraded integration dependencies (#1)


## 0.1.82 (2024-07-31)


### Improvements

- Bumped ocean version to ^0.9.7 (#1)


## 0.1.81 (2024-07-31)


### Improvements

- Bumped ocean version to ^0.9.6 (#1)


## 0.1.80 (2024-07-24)


### Improvements

- Bumped ocean version to ^0.9.5


## 0.1.79 (2024-07-10)


### Improvements

- Added the primary oncall user to the escalation policy blueprint


## 0.1.78 (2024-07-10)


### Improvements

- Bumped ocean version to ^0.9.4 (#1)


## 0.1.77 (2024-07-09)


### Improvements

- Bumped ocean version to ^0.9.3 (#1)


## 0.1.76 (2024-07-07)


### Improvements

- Bumped ocean version to ^0.9.2 (#1)


## 0.1.75 (2024-07-05)


### Improvements

- Added support for escalation policies


## 0.1.74 (2024-06-25)


### Features

- Added secondary on call user to PagerDuty Service (0.1.74)


### Improvements

- Oncall user is calculated dynamically based on escalation levels (0.1.74)


## 0.1.73 (2024-06-23)


### Improvements

- Bumped ocean version to ^0.9.1 (#1)


## 0.1.72 (2024-06-19)


### Improvements

- Bumped ocean version to ^0.9.0 (#1)


## 0.1.71 (2024-06-16)


### Improvements

- Bumped ocean version to ^0.8.0 (#1)


## 0.1.70 (2024-06-13)


### Improvements

- Bumped ocean version to ^0.7.1 (#1)


## 0.1.69 (2024-06-13)


### Improvements

- Bumped ocean version to ^0.7.0 (#1)


## 0.1.68 (2024-06-10)


### Improvements

- Bumped ocean version to ^0.6.0 (#1)


## 0.1.67 (2024-06-05)


### Improvements

- Bumped ocean version to ^0.5.27 (#1)


## 0.1.66 (2024-06-03)


### Improvements

- Bumped ocean version to ^0.5.25 (#1)


## 0.1.65 (2024-06-02)


### Improvements

- Bumped ocean version to ^0.5.24 (#1)


## 0.1.64 (2024-05-30)


### Improvements

- Bumped ocean version to ^0.5.23 (#1)
- Updated the base image used in the Dockerfile that is created during integration scaffolding from `python:3.11-slim-buster` to `python:3.11-slim-bookworm`


## 0.1.63 (2024-05-29)


### Improvements

- Bumped ocean version to ^0.5.22 (#1)


## 0.1.62 (2024-05-26)


### Improvements

- Bumped ocean version to ^0.5.21 (#1)


## 0.1.61 (2024-05-26)


### Improvements

- Bumped ocean version to ^0.5.20 (#1)
- Removed the config.yaml file due to unused overrides


## 0.1.60 (2024-05-23)


### Improvements

- Updated the assignees and user properties from type string to email


## 0.1.59 (2024-05-17)


### Improvements

- Added escalation levels to the service blueprint


## 0.1.58 (2024-05-16)


### Improvements

- Bumped ocean version to ^0.5.19 (#1)


## 0.1.57 (2024-05-13)


### Improvements

- Added priority and description properties to the incident blueprint
- Updated incident status and urgency to have colored meaning


## 0.1.56 (2024-05-12)


### Improvements

- Bumped ocean version to ^0.5.18 (#1)


## 0.1.55 (2024-05-01)


### Improvements

- Bumped ocean version to ^0.5.17 (#1)


## 0.1.54 (2024-05-01)


### Improvements

- Bumped ocean version to ^0.5.16 (#1)


## 0.1.53 (2024-04-30)


### Improvements

- Bumped ocean version to ^0.5.15 (#1)


## 0.1.52 (2024-04-26)


### Improvements

- Updated the who is oncall for a service to map the first escalation level


## 0.1.51 (2024-04-24)


### Improvements

- Bumped ocean version to ^0.5.14 (#1)


## 0.1.50 (2024-04-17)


### Improvements

- Bumped ocean version to ^0.5.12 (#1)


## 0.1.49 (2024-04-11)


### Improvements

- Bumped ocean version to ^0.5.11 (#1)


## 0.1.48 (2024-04-10)


### Improvements

- Bumped ocean version to ^0.5.10 (#1)


## 0.1.47 (2024-04-01)


### Improvements

- Bumped ocean version to ^0.5.9 (#1)


## 0.1.46 (2024-03-28)


### Improvements

- Bumped ocean version to ^0.5.8 (#1)


## 0.1.45 (2024-03-20)


### Improvements

- Bumped ocean version to ^0.5.7 (#1)


## 0.1.44 (2024-03-19)


### Improvements

- Updated the format for properties in the default blueprints


## 0.1.43 (2024-03-17)


### Improvements

- Bumped ocean version to ^0.5.6 (#1)


## 0.1.42 (2024-03-08)


### Improvements

- Added support for Pagerduty oncall schedules, allowing the user to see who is oncall over a period of time (PORT-6981)


## 0.1.41 (2024-03-06)


### Improvements

- Bumped ocean version to ^0.5.5 (#1)


## 0.1.40 (2024-03-03)


### Improvements

- Bumped ocean version to ^0.5.4 (#1)


## 0.1.39 (2024-03-03)


### Improvements

- Bumped ocean version to ^0.5.3 (#1)


## 0.1.38 (2024-02-21)


### Improvements

- Bumped ocean version to ^0.5.2 (#1)


## 0.1.37 (2024-02-20)


### Improvements

- Bumped ocean version to ^0.5.1 (#1)


## 0.1.36 (2024-02-18)


### Improvements

- Bumped ocean version to ^0.5.0 (#1)


## 0.1.35 (2024-02-12)


### Features

- Improved on the PagerDuty service blueprint by adding analytics data (PORT-6598)


## 0.1.34 (2024-01-26)


### Features

- Improved on the PagerDuty incident blueprint by adding analytics data


## 0.1.33 (2024-01-23)


### Improvements

- Bumped ocean version to ^0.4.17 (#1)


## 0.1.32 (2024-01-11)


### Improvements

- Bumped ocean version to ^0.4.16 (#1)


## 0.1.31 (2024-01-07)


### Improvements

- Bumped ocean version to ^0.4.15 (#1)


## 0.1.30 (2024-01-07)


### Improvements

- Bumped ocean version to ^0.4.14 (#1)


## 0.1.29 (2024-01-01)


### Improvements

- Bumped ocean version to ^0.4.13 (#1)


## 0.1.28 (2023-12-24)


### Improvements

- Bumped ocean version to ^0.4.12 (#1)


## 0.1.27 (2023-12-21)


### Improvements

- Bumped ocean version to ^0.4.11 (#1)


## 0.1.26 (2023-12-21)


### Improvements

- Bumped ocean version to ^0.4.10 (#1)


## 0.1.25 (2023-12-19)


### Features

- Added support for exporting PagerDuty schedules (#25)


## 0.1.24 (2023-12-14)


### Improvements

- Bumped ocean version to ^0.4.8 (#1)


## 0.1.23 (2023-12-05)


### Improvements

- Bumped ocean version to ^0.4.7 (#1)


## 0.1.22 (2023-12-04)


### Improvements

- Bumped ocean version to ^0.4.6 (#1)


## 0.1.21 (2023-12-03)


### Bug Fixes

- Fixed an issue where get_oncall_users only returned 1 on call instead of everyone (#251)


## 0.1.20 (2023-11-30)


### Improvements

- Bumped ocean version to ^0.4.5 (#1)


## 0.1.19 (2023-11-29)


### Improvements

- Enhance oncalls API with detailed logging (#19)


## 0.1.18 (2023-11-29)


### Improvements

- Bumped ocean version to ^0.4.4 (#1)
- Changed the httpx client to be the ocean's client for better connection error handling and request retries


## 0.1.17 (2023-11-23)


### Improvements

- Added retry handler to the pagerduty client to handle connection errors and rate limiting (#1)


## 0.1.16 (2023-11-23)


### Bug Fixes

- Fixed incomplete oncall list over the `Service` kind by adding pagination support to the request


## 0.1.15 (2023-11-21)


### Improvements

- Bumped ocean version to ^0.4.3 (#1)


## 0.1.14 (2023-11-08)


### Improvements

- Bumped ocean version to ^0.4.2 (#1)


## 0.1.13 (2023-11-03)


### Improvements

- Bumped ocean version to ^0.4.1 (#1)


## 0.1.12 (2023-11-01)


### Improvements

- Bumped ocean version to ^0.4.0 and handle ONCE event listener (#1)


## 0.1.11 (2023-10-29)


### Improvements

- Bumped ocean version to 0.3.2 (#1)


## 0.1.10 (2023-10-18)


### Improvements

- Changed api query api_query_params key in the port configuration to apiQueryParams (PORT-4965)


## 0.1.9 (2023-10-18)


### Features

- Extended api query abilities for services & incidents exporting (PORT-4965)


### Improvements

- Used async generator syntax to return exported kinds instead of waiting for all the data (PORT-4965)


## 0.1.8 (2023-10-17)


### Bug Fixes

- Fixed default mapping for the oncall user (PORT-4964)


## 0.1.7 (2023-09-27)


### Improvements

- Bumped ocean to version 0.3.1 (#1)


## 0.1.5 (2023-08-29)


### Improvements

- Changed the `app_host` to not be required for the installation (PORT-4527)
- Bumped Ocean to 0.2.3 (#1)


## 0.1.4 (2023-08-11)


### Improvements

- Optimized dockerfile to produce smaller images (PORT-4485)


## 0.1.3 (2023-08-11)


### Improvements

- Upgraded ocean to version 0.2.2


## 0.1.2 (2023-08-09)


### Improvements

- Integration syntax improvements


## 0.1.1 (2023-08-07)


### Features

- Added oncall user and improved on service url (#1)


## 0.1.0 (2023-07-30)


### Features

- Implemented Pagerduty integration using Ocean (#0)
