# Changelog - Ocean - notion

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.1.0-beta (2026-12-28)


### Features

- Added the Notion integration: users, databases, data sources with their property schema, pages and database rows with their status and properties, and comments, with live events through Notion webhooks and incremental resync for pages and data sources.
- Supports OAuth installations on Port's hosted runtime: the client reads the refreshed access token Port writes, live events arrive from Port's Notion app re-signed per installation, and events from other workspaces are dropped.

