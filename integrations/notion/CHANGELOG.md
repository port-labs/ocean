# Changelog - Ocean - notion

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.1.3-beta (2026-12-29)


### Features

- Added OAuth installation through Port's Notion app. Port delivers live events to OAuth installations, so there is no webhook subscription or verification token to set up.


## 0.1.2-beta (2026-12-29)


### Features

- Added live events through Notion webhooks: pages, data sources, databases and comments update within seconds. Every event's `X-Notion-Signature` is verified, and on Port's hosted runtime the verification token is stored as an organization secret.


## 0.1.1-beta (2026-12-29)


### Features

- Added the `comment` kind: open comments on pages, related to their page and author. `includeInlineComments` also syncs comments on a page's text and blocks.


## 0.1.0-beta (2026-12-29)


### Features

- Added the Notion integration: users, databases, data sources with their property schema, and pages and database rows with their status and every property, with incremental resync for pages and data sources.
