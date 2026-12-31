# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.2.36 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.2.35 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.2.34 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.2.33 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.2.32 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.2.31 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.2.30 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.2.29 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.2.28 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.2.27 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.2.26 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.2.25 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.2.24 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.2.23 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.2.22 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.2.21 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.2.20 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.2.19 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.2.18 (2026-12-14)


### Features

- Add installationDocs for install modal embedded documentation.


## 0.2.17 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.2.16 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.2.15 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.2.14 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.2.13 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.2.12 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.2.11 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.2.10 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.2.9 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.2.8 (2026-11-30)


### Improvements

- Self-service action inputs now extend Ocean core AbstractActionInput for consistent validation errors.


## 0.2.7 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.2.6 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.2.5 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.2.4 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.2.3 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.2.2 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.2.1 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.2.0 (2026-11-23)


### Features

- Add enablePortMcp on create_session and send_message to inject the workflow user's Port JWT into Devin session_secrets under MCP_PORT_TOKEN.


## 0.1.0 (2026-10-20)


### Features

- Added resync support for the `session`, `playbook`, `knowledge-note` and `secret` kinds via the Devin v3 API.
- Added four integration actions: `create_session`, `send_message`, `terminate_session` and `archive_session`, invokable from Port workflows and self-service actions. Each best-effort upserts the `devin_session` entity.
- Added poll-based run tracking for `create_session` and `send_message` with `reportCompletion`. Sessions are tagged with the Port run's external ID; the tracker posts session messages to the run log, records when the turn started and ended, completes the run with the session output, and recovers in-flight runs after a restart.


### Improvements

- Parse Devin list payloads in best-effort mode so one bad session or message does not fail session tracking.
