# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.13.1 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.13.0 (2026-12-31)


### Improvements

- Aligned the default blueprints and mapping with the defaults Port creates when it sets up the integration, so new installations start with the same data model. Removed the serviceDependency kind from the defaults, and linked monitors, SLOs, services and users to Datadog teams and services


## 0.12.33 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.12.32 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.12.31 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.12.30 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.12.29 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.12.28 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.12.27 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.12.26 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.12.25 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.12.24 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.12.23 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.12.22 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.12.21 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.12.20 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.12.19 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.12.18 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.12.17 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.12.16 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.12.15 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.12.14 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.12.13 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.12.12 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.12.11 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.12.10 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.12.9 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.12.8 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.12.7 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.12.6 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.12.5 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.12.4 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.12.3 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.12.2 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.12.1 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.12.0 (2026-11-24)


### Features

- Added test connection (probe) support, verifying the Datadog credentials and read access for each resource kind, per organization in multi-org setups


## 0.11.2 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.11.1 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.11.0 (2026-11-22)


### Features

- Added incremental sync for Datadog teams, roles and catalog entities, loading those created or modified since the last cursor from audit events (including team and role membership changes)


## 0.10.0 (2026-11-19)


### Features

- Added incremental sync for Datadog SLOs, loading SLOs created or modified since the last cursor (and, with includeRestrictionPolicy, SLOs whose restriction policy changed) from audit events


## 0.9.0 (2026-11-19)


### Features

- Added incremental sync for Datadog users and services, loading users and services created or modified since the last cursor from audit events


## 0.8.3 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.8.2 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.8.1 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.8.0 (2026-11-18)


### Features

- Added incremental sync for Datadog SLO histories, refreshing the current time window (and the window that just closed) for all SLOs


## 0.7.18 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.7.17 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.7.16 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.7.15 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.7.14 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.7.13 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.7.12 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.7.11 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.7.10 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.7.9 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.7.8 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.7.7 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.7.6 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.7.5 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.7.4 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.7.3 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.7.2 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.7.1 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.7.0 (2026-10-29)


### Features

- Add catalogEntity kind ingesting every Datadog Software Catalog entity kind with its declared relations, narrowed by the optional entityKinds selector


## 0.6.105 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.6.104 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.6.103 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.6.102 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.6.101 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.6.100 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.6.99 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.6.98 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.6.97 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.6.96 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.6.95 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.6.94 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.6.93 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.6.92 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.6.91 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 0.6.90 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 0.6.89 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 0.6.88 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 0.6.87 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 0.6.86 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 0.6.85 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 0.6.84 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 0.6.83 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 0.6.82 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 0.6.81 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 0.6.80 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 0.6.79 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 0.6.78 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 0.6.77 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 0.6.76 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 0.6.75 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 0.6.74 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 0.6.73 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 0.6.72 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 0.6.71 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 0.6.70 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 0.6.69 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 0.6.68 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 0.6.67 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 0.6.66 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 0.6.65 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 0.6.64 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 0.6.63 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 0.6.62 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 0.6.61 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 0.6.60 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 0.6.59 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 0.6.58 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 0.6.57 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 0.6.56 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 0.6.55 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 0.6.54 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 0.6.53 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 0.6.52 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 0.6.51 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 0.6.50 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 0.6.49 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 0.6.48 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 0.6.47 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 0.6.46 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 0.6.45 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 0.6.44 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 0.6.43 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.6.42 (2026-08-03)


### Improvements

Added `skipWebhookCreation` configuration option to prevent the integration from creating webhook subscriptions in Datadog.


## 0.6.41 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 0.6.40 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 0.6.39 (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 0.6.38 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 0.6.37 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 0.6.36 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 0.6.35 (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 0.6.34 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 0.6.33 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 0.6.32 (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 0.6.31 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 0.6.30 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 0.6.29 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 0.6.28 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 0.6.27 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 0.6.26 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 0.6.25 (2026-07-21)


### Improvements

- Upgraded integration dependencies (#1)


## 0.6.24 (2026-07-20)


### Features

- Expanded multi-org enrichment by stamping `__org_name` alongside `__org_id` on every ingested resource, enabling dashboard filters and entity mappings to reference organization names instead of opaque IDs.


## 0.6.23 (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 0.6.22 (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


## 0.6.21 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.3


## 0.6.20 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.2


## 0.6.19 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.1


## 0.6.18 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.45.0


## 0.6.17 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.44.14


## 0.6.16 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.13


## 0.6.15 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.12


## 0.6.14 (2026-07-13)


### Improvements

- Bumped ocean version to ^0.44.11


## 0.6.13 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.10


## 0.6.12 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.9


## 0.6.11 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.8


## 0.6.10 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.7


## 0.6.9 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.6


## 0.6.8 (2026-07-06)


### Improvements

- Made fetching Datadog orgs during validation optional


## 0.6.7 (2026-07-02)


### Improvements

- Bumped ocean version to ^0.44.5


## 0.6.6 (2026-06-30)


### Improvements

- Bumped ocean version to ^0.44.4


## 0.6.5 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.3


## 0.6.4 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.2


## 0.6.3 (2026-06-25)


### Improvements

- Bumped ocean version to ^0.44.1


## 0.6.2 (2026-06-25)


### Improvements

- All Pydantic imports modified to v1 in order to allow for gradual migration to v2


## 0.6.1 (2026-06-22)


### Improvements

- Bumped ocean version to ^0.43.19


## 0.6.0 (2026-06-21)


### Features

- Added support for syncing resources from multiple Datadog organizations in a single integration.


## 0.5.4 (2026-06-15)


### Improvements

- Bumped ocean version to ^0.43.18


## 0.5.3 (2026-06-15)


### Improvements

- Add option to allow enriching roles with users


## 0.5.2 (2026-06-11)


### Improvements

- Bumped ocean version to ^0.43.17


## 0.5.1 (2026-06-09)


### Improvements

- Bumped ocean version to ^0.43.16


## 0.5.0 (2026-06-08)


### Features

- Added dual-source live event ingestion for Datadog: monitor notifications (`/monitor-events`) and audit-trail forwarding (`/audit-trail`) with dedicated processors per source.
- Added audit-trail processors for monitor, user, team, SLO, and role assets to handle CRUD/access-management updates in near real time.

### Bug Fixes

- Reworked Datadog live-event bootstrap to reliably create/update webhook configuration and to automatically provision monitor notification rules.


## 0.4.4 (2026-06-07)


### Improvements

- Bumped ocean version to ^0.43.15


## 0.4.3 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.14


## 0.4.2 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.13


## 0.4.1 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.12


## 0.4.0 (2026-06-02)


### Improvements

- Refactored the Datadog integration to use a modular exporter architecture, extracting resource-specific logic from the monolithic client into dedicated exporter classes
- Added `role` resource kind support
- Added optional restriction policy enrichment selector for monitors and SLOs


## 0.3.161 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.11


## 0.3.160 (2026-06-01)


### Improvements

- Bumped ocean version to ^0.43.10


## 0.3.159 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.9


## 0.3.158 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.8


## 0.3.157 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.7


## 0.3.156 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.6


## 0.3.155 (2026-05-29)


### Improvements

- Bumped ocean version to ^0.43.4


## 0.3.154 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.3


## 0.3.153 (2026-05-28)


### Bug Fixes

- Retry Datadog API 500 and 512 responses during deep pagination (monitors, SLOs, and other list endpoints)
- Fix metrics query rate-limit handling to re-request after waiting when approaching quota


## 0.3.152 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.2


## 0.3.151 (2026-05-26)


### Improvements

- Bumped ocean version to ^0.43.1


## 0.3.150 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.43.0


## 0.3.149 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.11


## 0.3.148 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.10


## 0.3.147 (2026-05-24)


### Improvements

- Bumped ocean version to ^0.42.9


## 0.3.146 (2026-05-21)


### Improvements

- Add missing field metadata for schema validation compliance


## 0.3.145 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.8


## 0.3.144 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.7


## 0.3.143 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.6


## 0.3.142 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.5


## 0.3.141 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.4


## 0.3.140 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.3


## 0.3.139 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.2


## 0.3.138 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.1


## 0.3.137 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.0


## 0.3.136 (2026-05-13)


### Improvements

- Bumped ocean version to ^0.41.9


## 0.3.135 (2026-05-12)


### Improvements

- Bumped ocean version to ^0.41.8


## 0.3.134 (2026-05-07)


### Improvements

- Bumped ocean version to ^0.41.7


## 0.3.133 (2026-04-30)


### Improvements

- Bumped ocean version to ^0.41.6


## 0.3.132 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.3.131 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.3.130 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.4


## 0.3.129 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.3


## 0.3.128 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.2


## 0.3.127 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.1


## 0.3.126 (2026-04-20)


### Improvements

- Bumped ocean version to ^0.41.0


## 0.3.125 (2026-04-16)


### Improvements

- Bumped ocean version to ^0.40.7


## 0.3.124 (2026-04-15)


### Improvements

- Bumped ocean version to ^0.40.6


## 0.3.123 (2026-04-12)


### Improvements

- Bumped ocean version to ^0.40.5


## 0.3.122 (2026-04-09)


### Improvements

- Bumped ocean version to ^0.40.4


## 0.3.121 (2026-04-08)


### Improvements

- Bumped ocean version to ^0.40.3


## 0.3.120 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.2


## 0.3.119 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.1


## 0.3.118 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.0


## 0.3.117 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.39.1


## 0.3.116 (2026-04-05)


### Improvements

- Bumped ocean version to ^0.39.0


## 0.3.115 (2026-03-30)


### Improvements

- Bumped ocean version to ^0.38.27


## 0.3.114 (2026-03-25)


### Improvements

- Bumped ocean version to ^0.38.24


## 0.3.113 (2026-03-24)


### Improvements

- Bumped ocean version to ^0.38.23


## 0.3.112 (2026-03-22)


### Improvements

- Bumped ocean version to ^0.38.22


## 0.3.111 (2026-03-19)


### Improvements

- Bumped ocean version to ^0.38.21


## 0.3.110 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.20


## 0.3.109 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.19


## 0.3.108 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.18


## 0.3.107 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.17


## 0.3.106 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.16


## 0.3.105 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.14


## 0.3.104 (2026-03-12)


### Improvements

- Bumped ocean version to ^0.38.12


## 0.3.103 (2026-03-11)


### Improvements

- Bumped ocean version to ^0.38.11


## 0.3.102 (2026-03-10)


### Improvements

- Bumped ocean version to ^0.38.10


## 0.3.101 (2026-03-09)


### Improvements

- Bumped ocean version to ^0.38.9


## 0.3.100 (2026-03-08)


### Improvements

- Bumped ocean version to ^0.38.7


## 0.3.99 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.6


## 0.3.98 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.5


## 0.3.97 (2026-03-02)


### Improvements

- Bumped ocean version to ^0.38.4


## 0.3.96 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.3


## 0.3.95 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.2


## 0.3.94 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.1


## 0.3.93 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.0


## 0.3.92 (2026-02-25)


### Improvements

- Bumped ocean version to ^0.37.3


## 0.3.91 (2026-02-24)


### Improvements

- Bumped ocean version to ^0.37.2


## 0.3.90 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.1


## 0.3.89 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.0


## 0.3.88 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.36.0


## 0.3.87 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.35.8


## 0.3.86 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.7


## 0.3.85 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.6


## 0.3.84 (2026-02-12)


### Improvements

- Bumped ocean version to ^0.35.5


## 0.3.83 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.4


## 0.3.82 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.3


## 0.3.81 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.1


## 0.3.80 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.0


## 0.3.79 (2026-01-29)


### Improvements

- Bumped ocean version to ^0.34.0


## 0.3.78 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.1


## 0.3.77 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.0


## 0.3.76 (2026-01-26)


### Improvements

- Bumped ocean version to ^0.32.17


## 0.3.75 (2026-01-22)


### Improvements

- Bumped ocean version to ^0.32.16


## 0.3.74 (2026-01-21)


### Improvements

- Bumped ocean version to ^0.32.15


## 0.3.73 (2026-01-20)


### Improvements

- Bumped ocean version to ^0.32.14


## 0.3.72 (2026-01-16)


### Improvements

- Bumped ocean version to ^0.32.13


## 0.3.71 (2026-01-15)


### Improvements

- Bumped ocean version to ^0.32.12


## 0.3.70 (2026-01-14)


### Improvements

- Bumped ocean version to ^0.32.11


## 0.3.69 (2026-01-11)


### Improvements

- Bumped ocean version to ^0.32.10


## 0.3.68 (2026-01-05)


### Improvements

- Fixed an issue in the default `team` and `user` mappings where an incorrect created_at filter caused data ingestion to fail.


## 0.3.67 (2025-12-24)


### Improvements

- Bumped ocean version to ^0.32.9


## 0.3.66 (2025-12-23)


### Improvements

- Bumped ocean version to ^0.32.8


## 0.3.65 (2025-12-22)


### Improvements

- Bumped ocean version to ^0.32.7


## 0.3.64 (2025-12-18)


### Improvements

- Bumped ocean version to ^0.32.5


## 0.3.63 (2025-12-16)


### Improvements

- Bumped ocean version to ^0.32.4


## 0.3.62 (2025-12-15)


### Improvements

- Bumped ocean version to ^0.32.3


## 0.3.61 (2025-12-14)


### Improvements

- Bumped ocean version to ^0.32.2


## 0.3.60 (2025-12-10)


### Improvements

- Bumped ocean version to ^0.32.1


## 0.3.59 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.32.0


## 0.3.58 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.7


## 0.3.57 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.6


## 0.3.56 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.4


## 0.3.55 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.3


## 0.3.54 (2025-12-07)


### Improvements

- Bumped ocean version to ^0.31.2


## 0.3.53 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.1


## 0.3.52 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.0


## 0.3.51 (2025-12-03)


### Improvements

- Bumped ocean version to ^0.30.7


## 0.3.50 (2025-12-01)


### Improvements

- Bumped ocean version to ^0.30.6


## 0.3.49 (2025-11-27)


### Improvements

- Bumped ocean version to ^0.30.5


## 0.3.48 (2025-11-26)


### Improvements

- Bumped ocean version to ^0.30.4


## 0.3.47 (2025-11-25)


### Improvements

- Bumped ocean version to ^0.30.3


## 0.3.46 (2025-11-24)


### Improvements

- Bumped ocean version to ^0.30.2


## 0.3.45 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.1


## 0.3.44 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.0


## 0.3.43 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.29.10


## 0.3.42 (2025-11-20)


### Improvements

- Bumped ocean version to ^0.29.9


## 0.3.41 (2025-11-19)


### Improvements

- Bumped ocean version to ^0.29.8


## 0.3.40 (2025-11-18)


### Improvements

- Bumped ocean version to ^0.29.7


## 0.3.39 (2025-11-17)


### Improvements

- Bumped ocean version to ^0.29.6


## 0.3.38 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.5


## 0.3.37 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.4


## 0.3.36 (2025-11-09)


### Improvements

- Bumped starlette version to 0.49.3


## 0.3.35 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.3


## 0.3.34 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.2


## 0.3.33 (2025-11-06)


### Improvements

- Bumped ocean version to ^0.29.1


## 0.3.32 (2025-11-04)


### Improvements

- Bumped ocean version to ^0.29.0


## 0.3.31 (2025-11-02)


### Improvements

- Bumped ocean version to ^0.28.19


## 0.3.30 (2025-10-27)


### Improvements

- Bumped ocean version to ^0.28.18


## 0.3.29 (2025-10-26)


### Improvements

- Bumped ocean version to ^0.28.17


## 0.3.28 (2025-10-21)


### Improvements

- Bumped ocean version to ^0.28.16


## 0.3.27 (2025-10-20)


### Improvements

- Bumped ocean version to ^0.28.15


## 0.3.26 (2025-10-15)


### Improvements

- Bumped ocean version to ^0.28.14


## 0.3.25 (2025-10-13)


### Improvements

- Added support for live events for Service Dependencies


## 0.3.24 (2025-09-30)


### Improvements

- Bumped ocean version to ^0.28.12


## 0.3.23 (2025-09-28)


### Improvements

- Bumped ocean version to ^0.28.11


## 0.3.22 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.9


## 0.3.21 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.8


## 0.3.20 (2025-09-22)


### Improvements

- Added recommendedInstallationMethod: Saas to integration spec - enables showing a recommended option for the installation method in the dropdown on the frontend when installing a new data source


## 0.3.19 (2025-09-17)


### Improvements

- Bumped ocean version to ^0.28.7


## 0.3.18 (2025-09-16)


### Improvements

- Bumped ocean version to ^0.28.5


## 0.3.17 (2025-09-10)


### Improvements

- Bumped ocean version to ^0.28.4


## 0.3.16 (2025-09-08)


### Improvements

- Bumped ocean version to ^0.28.3


## 0.3.15 (2025-08-28)


### Improvements

- Bumped ocean version to ^0.28.2


## 0.3.14 (2025-08-27)


### Improvements

- Bumped ocean version to ^0.28.1


## 0.3.13 (2025-08-25)


### Improvements

- Bumped ocean version to ^0.28.0


## 0.3.12 (2025-08-24)


### Improvements

- Bumped ocean version to ^0.27.10


## 0.3.11 (2025-08-20)


### Improvements

- Bumped ocean version to ^0.27.9


## 0.3.10 (2025-08-18)


### Improvements

- Bumped ocean version to ^0.27.8


## 0.3.9 (2025-08-17)


### Improvements

- Bumped ocean version to ^0.27.7


## 0.3.8 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.6


## 0.3.7 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.5


## 0.3.6 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.3


## 0.3.5 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.2


## 0.3.4 (2025-08-07)


### Improvements

- Bumped ocean version to ^0.27.1


## 0.3.3 (2025-08-05)


### Improvements

- Bumped ocean version to ^0.27.0


## 0.3.2 (2025-08-04)


### Improvements

- Bumped ocean version to ^0.26.3


## 0.3.1 (2025-08-03)


### Improvements

- Bumped ocean version to ^0.26.2


## 0.3.0 (2025-07-23)


### Improvements

- Added support for `Service Dependency` kind


## 0.2.80 (2025-07-20)


### Improvements

- Bumped ocean version to ^0.26.1


## 0.2.79 (2025-07-16)


### Improvements

- Bumped ocean version to ^0.25.5


## 0.2.78 (2025-07-07)


### Improvements

- Bumped ocean version to ^0.25.0


## 0.2.77 (2025-07-02)


### Improvements

- Bumped ocean version to ^0.24.22


## 0.2.76 (2025-06-30)


### Improvements

- Bumped ocean version to ^0.24.21


## 0.2.75 (2025-06-26)


### Improvements

- Bumped ocean version to ^0.24.20


## 0.2.74 (2025-06-25)


### Improvements

- Bumped ocean version to ^0.24.19


## 0.2.73 (2025-06-24)


### Improvements

- Bumped ocean version to ^0.24.18


## 0.2.72 (2025-06-23)


### Improvements

- Bumped ocean version to ^0.24.17


## 0.2.71 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.16


## 0.2.70 (2025-06-22)


### Improvements

- Upgraded integration requests dependency (#1)


## 0.2.69 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.15


## 0.2.68 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.2.67 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.2.66 (2025-06-16)


### Improvements

- Bumped ocean version to ^0.24.11


## 0.2.65 (2025-06-15)


### Improvements

- Bumped ocean version to ^0.24.10


## 0.2.64 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.8


## 0.2.63 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.7


## 0.2.62 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.6


## 0.2.61 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.5


## 0.2.60 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.4


## 0.2.59 (2025-06-08)


### Improvements

- Bumped ocean version to ^0.24.3


## 0.2.58 (2025-06-04)


### Improvements

- Bumped ocean version to ^0.24.2


## 0.2.57 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.1


## 0.2.56 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.0


## 0.2.55 (2025-06-01)


### Improvements

- Bumped ocean version to ^0.23.5


## 0.2.54 (2025-05-29)


### Improvements

- Bumped ocean version to ^0.23.4


## 0.2.53 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.3


## 0.2.52 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.2


## 0.2.51 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.1


## 0.2.50 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.0


## 0.2.49 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.12


## 0.2.48 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.11


## 0.2.47 (2025-05-20)


### Improvements

- Bumped ocean version to ^0.22.10


## 0.2.46 (2025-05-19)


### Improvements

- Bumped ocean version to ^0.22.9


## 0.2.45 (2025-05-15)


### Improvements

- Bumped ocean version to ^0.22.8


## 0.2.44 (2025-05-12)


### Improvements

- Bumped ocean version to ^0.22.7


## 0.2.43 (2025-05-06)


### Improvements

- Bumped ocean version to ^0.22.6


## 0.2.42 (2025-04-30)


### Bug Fixes

- Fixed member relation in Datadog teams default mapping


## 0.2.41 (2025-04-27)


### Bug Fixes

- Resolved "h11 accepts some malformed Chunked-Encoding bodies" h11 vulnerability

### Improvements

- Bumped ocean version to ^0.22.5


## 0.2.40 (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.4


## 0.2.39 (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.3


## 0.2.38 (2025-04-07)


### Improvements

- Bumped ocean version to ^0.22.2


## 0.2.37 (2025-04-03)


### Improvements

- Bumped ocean version to ^0.22.1


## 0.2.36 (2024-03-27)


### Improvements

- Transitioned live events management to ocean’s `LiveEventProcessorManager` to streamline processing


## 0.2.35 (2025-03-24)


### Improvements

- Bumped ocean version to ^0.22.0


## 0.2.34 (2025-03-19)


### Improvements

- Introduced a few flexibility enablements in the sloHistory kind:
  - Set period in Days, not just in Months
  - Set the concurrency of the history pulling dynamically


## 0.2.33 (2025-03-13)


### Improvements

- Bumped ocean version to ^0.21.5


## 0.2.32 (2025-03-12)


### Improvements

- Bumped ocean version to ^0.21.4


## 0.2.31 (2025-03-10)


### Improvements

- Bumped ocean version to ^0.21.3


## 0.2.30 (2025-03-09)


### Improvements

- Bumped ocean version to ^0.21.1


## 0.2.29 (2025-03-03)


### Improvements

- Bumped ocean version to ^0.21.0


## 0.2.28 (2025-02-26)


### Improvements

- Bumped ocean version to ^0.20.4


## 0.2.27 (2025-02-25)


### Improvements

- Bumped ocean version to ^0.20.4


## 0.2.26 (2025-02-24)


### Improvements

- Bumped ocean version to ^0.20.3


## 0.2.25 (2025-02-23)


### Improvements

- Bumped ocean version to ^0.20.2


## 0.2.24 (2025-02-23)


### Improvements

- Bumped ocean version to ^0.20.1


## 0.2.23 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.20.0


## 0.2.22 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.3


## 0.2.21 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.2


## 0.2.20 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.1


## 0.2.19 (2025-02-13)


### Improvements

- Bumped cryptography version to ^44.0.1


## 0.2.18 (2025-02-09)


### Improvements

- Bumped ocean version to ^0.18.9


## 0.2.17 (2025-02-04)


### Improvements

- Bumped ocean version to ^0.18.8


## 0.2.16 (2025-01-29)


### Improvements

- Bumped ocean version to ^0.18.6


## 0.2.15 (2025-01-28)


### Improvements

- Bumped ocean version to ^0.18.5


## 0.2.14 (2025-01-23)


### Improvements

- Bumped ocean version to ^0.18.4


## 0.2.13 (2025-01-22)


### Improvements

- Bumped ocean version to ^0.18.3


## 0.2.12 (2025-01-22)


### Improvements

- Updated mappings to have typed array items


## 0.2.11 (2025-01-22)


### Improvements

- Bumped ocean version to ^0.18.2


## 0.2.10 (2025-01-21)


### Improvements

- Bumped ocean version to ^0.18.1


## 0.2.9 (2025-01-19)


### Improvements

- Bumped ocean version to ^0.18.0


## 0.2.8 (2025-01-16)


### Improvements

- Bumped ocean version to ^0.17.8


## 0.2.7 (2025-01-15)


### Improvements

- Bumped jinja version to 3.1.5


## 0.2.6 (2025-01-12)


### Improvements

- Bumped ocean version to ^0.17.7


## 0.2.5 (2025-01-08)


### Improvements

- Bumped ocean version to ^0.17.6


## 0.2.4 (2025-01-07)


### Improvements

- Bumped ocean version to ^0.17.5


## 0.2.3 (2025-01-02)


### Improvements

- Bumped ocean version to ^0.17.4


## 0.2.2 (2025-01-02)


### Bug Fixes

- Fixed the OAuth2 integration mapping for plain text values


## 0.2.1 (2025-01-02)


### Improvements

- Bumped ocean version to ^0.17.3


## 0.2.0 (2025-01-01)


### Features

- Added Datadog support for OAuth2 authentication


## 0.1.72 (2024-12-31)


### Improvements

- Bumped ocean version to ^0.17.2


## 0.1.71 (2024-12-30)


### Improvements

- Added Datadog Users and Teams


## 0.1.70 (2024-12-30)


### Improvements

- Added title to the configuration properties


## 0.1.69 (2024-12-26)


### Improvements

- Bumped ocean version to ^0.16.1


## 0.1.68 (2024-12-24)


### Improvements

- Bumped ocean version to ^0.16.0


## 0.1.67 (2024-12-22)


### Improvements

- Bumped ocean version to ^0.15.3


## 0.1.66 (2024-12-15)


### Improvements

- Bumped ocean version to ^0.15.2


## 0.1.65 (2024-12-15)


### Improvements

- Bumped ocean version to ^0.15.1


## 0.1.64 (2024-12-12)


### Improvements

- Bumped ocean version to ^0.15.0


## 0.1.63 (2024-12-10)


### Improvements

- Bumped ocean version to ^0.14.7


## 0.1.62 (2024-12-04)


### Improvements

- Bumped ocean version to ^0.14.6


## 0.1.61 (2024-12-04)


### Improvements

- Remove `slo_history` from default installations


## 0.1.60 (2024-12-04)


### Improvements

- Bumped ocean version to ^0.14.5


## 0.1.59 (2024-12-2)


### Improvements

- Added support for syncing cloud resources from Datadog.
- Included blueprints and entity mappings for cloud resource ingestion.

## 0.1.58 (2024-11-28)


### Bug Fixes

- Fixed SLO history configuration parsing and improved error handling:
  - Added descriptive field documentation for configuration parameters
  - Changed validation to use warnings instead of errors
  - Fixed field alias to match schema
  - Added detailed warning messages for troubleshooting
  - Updated default period from 12 to 6 months for better performance


## 0.1.57 (2024-11-25)


### Improvements

- Bumped ocean version to ^0.14.3


## 0.1.56 (2024-11-25)


### Improvements

- Bumped ocean version to ^0.14.2


## 0.1.55 (2024-11-21)


### Improvements

- Bumped ocean version to ^0.14.1


## 0.1.54 (2024-11-12)


### Improvements

- Bumped ocean version to ^0.14.0


## 0.1.53 (2024-11-12)


### Improvements

- Bumped ocean version to ^0.13.1


## 0.1.52 (2024-11-10)


### Improvements

- Bumped ocean version to ^0.13.0


## 0.1.51 (2024-11-10)


### Improvements

- Bumped ocean version to ^0.12.9


## 0.1.50 (2024-11-06)


### Improvements

- Bumped ocean version to ^0.12.8


## 0.1.49 (2024-10-23)


### Improvements

- Bumped ocean version to ^0.12.7


## 0.1.48 (2024-10-22)


### Improvements

- Bumped ocean version to ^0.12.6


## 0.1.47 (2024-10-14)


### Improvements

- Bumped ocean version to ^0.12.4


## 0.1.46 (2024-10-09)


### Improvements

- Bumped ocean version to ^0.12.3


## 0.1.45 (2024-10-08)


### Improvements

- Bumped ocean version to ^0.12.2


## 0.1.44 (2024-10-01)


### Improvements

- Bumped ocean version to ^0.12.1


## 0.1.43 (2024-09-29)


### Improvements

- Bumped ocean version to ^0.11.0


## 0.1.42 (2024-09-22)


### Improvements

- Bumped ocean version to ^0.10.12


## 0.1.41 (2024-09-17)


### Improvements

- Bumped ocean version to ^0.10.11


## 0.1.40 (2024-09-12)


### Improvements

- Bumped ocean version to ^0.10.10 (#1)


## 0.1.39 (2024-09-05)


### Improvements

- Bumped ocean version to ^0.10.9 (#1)


## 0.1.38 (2024-09-04)


### Improvements

- Bumped ocean version to ^0.10.8 (#1)


## 0.1.37 (2024-09-02)


### Improvements

- Support for custom `env` and `service` tags in when fetching metrics


## 0.1.36 (2024-09-01)


### Improvements

- Bumped ocean version to ^0.10.7 (#1)


## 0.1.35 (2024-08-30)


### Improvements

- Bumped ocean version to ^0.10.5 (#1)


## 0.1.34 (2024-08-28)


### Improvements

- Bumped ocean version to ^0.10.4 (#1)


## 0.1.33 (2024-08-28)


### Improvements

- Bumped ocean version to ^0.10.3 (#1)


## 0.1.32 (2024-08-26)


### Improvements

- Bumped ocean version to ^0.10.2 (#1)


## 0.1.31 (2024-08-26)


### Improvements

- Bumped ocean version to ^0.10.1 (#1)


## 0.1.30 (2024-08-22)


### Improvements

- Bumped ocean version to ^0.10.0 (#1)


## 0.1.29 (2024-08-20)


### Improvements

- Bumped ocean version to ^0.9.14 (#1)


## 0.1.28 (2024-08-19)


### Features

- Added the `serviceMetric` resource to the Datadog integration, enabling users to fetch specific metrics using filters like `metric`, `env`, `service`, and `timeframe`


## 0.1.27 (2024-08-13)


### Improvements

- Bumped ocean version to ^0.9.13 (#1)


## 0.1.26 (2024-08-11)


### Improvements

- Bumped ocean version to ^0.9.12 (#1)


## 0.1.25 (2024-08-05)


### Improvements

- Bumped ocean version to ^0.9.11 (#1)


## 0.1.24 (2024-08-04)


### Improvements

- Bumped ocean version to ^0.9.10 (#1)


## 0.1.23 (2024-08-01)


### Improvements

- Added _target='blank' attribute to spec links to open a new browser tab instead of the current browser.


## 0.1.22 (2024-07-31)


### Improvements

- Upgraded integration dependencies (#1)


## 0.1.21 (2024-07-31)


### Improvements

- Bumped ocean version to ^0.9.7 (#1)


## 0.1.20 (2024-07-31)


### Improvements

- Bumped ocean version to ^0.9.6 (#1)


## 0.1.19 (2024-07-25)


### Features

- Add the datadog host blueprint


## 0.1.18 (2024-07-24)


### Improvements

- Bumped ocean version to ^0.9.5


## 0.1.17 (2024-07-10)


### Improvements

- Bumped ocean version to ^0.9.4 (#1)


## 0.1.16 (2024-07-09)


### Improvements

- Bumped ocean version to ^0.9.3 (#1)


## 0.1.15 (2024-07-07)


### Improvements

- Bumped ocean version to ^0.9.2 (#1)


## 0.1.14 (2024-07-04)


### Improvements

- Added support to fetch SLOs history back to 1 year ago (#1)


## 0.1.13 (2024-07-01)


### Improvements

- Changed the way we handle concurrency from asyncio gather to use a queuing mechanism to reduce the chance of rate limit


## 0.1.12 (2024-07-01)


### Improvements

- Added support for SLO history (#1)


### Bug Fixes

- Changed Target and Warning threshold to number instead of string in SLO blueprint (#2)


## 0.1.11 (2024-06-23)


### Improvements

- Bumped ocean version to ^0.9.1 (#1)


## 0.1.10 (2024-06-19)


### Improvements

- Bumped ocean version to ^0.9.0 (#1)


## 0.1.9 (2024-06-16)


### Improvements

- Bumped ocean version to ^0.8.0 (#1)


## 0.1.8 (2024-06-13)


### Improvements

- Bumped ocean version to ^0.7.1 (#1)


## 0.1.7 (2024-06-13)


### Improvements

- Bumped ocean version to ^0.7.0 (#1)


## 0.1.6 (2024-06-10)


### Improvements

- Bumped ocean version to ^0.6.0 (#1)


## 0.1.5 (2024-06-05)


### Improvements

- Bumped ocean version to ^0.5.27 (#1)


## 0.1.4 (2024-06-03)


### Improvements

- Bumped ocean version to ^0.5.25 (#1)


## 0.1.3 (2024-06-02)


### Improvements

- Bumped ocean version to ^0.5.24 (#1)


## 0.1.2 (2024-05-30)


### Improvements

- Bumped ocean version to ^0.5.23 (#1)
- Updated the base image used in the Dockerfile that is created during integration scaffolding from `python:3.11-slim-buster` to `python:3.11-slim-bookworm`


## 0.1.1 (2024-05-29)


### Improvements

- Bumped ocean version to ^0.5.22 (#1)


## 0.1.0 (2024-05-28)


### Features

- Implemented Datadog integration to bring host, monitor, service catalog and SLO entities (PORT-5633)
