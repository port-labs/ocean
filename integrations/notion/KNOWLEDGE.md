# Notion integration knowledge

## Docs

- API reference: https://developers.notion.com/reference/intro
- Changes by version: https://developers.notion.com/reference/changes-by-version
- Webhooks: https://developers.notion.com/reference/webhooks
- Webhook events: https://developers.notion.com/reference/webhooks-events-delivery

## Integration-wide

- Base URL: `https://api.notion.com/v1`. No regional or self-hosted variants.
- App host (deep links): every object has its own `url` (`https://app.notion.com/p/...`). Notion says these URLs aren't stable, so identifiers are always the object `id`. Source: https://developers.notion.com/reference/versioning
- Auth: `Authorization: Bearer <internal integration secret>`, which starts with `ntn_` (older ones with `secret_`). It doesn't expire. Source: https://developers.notion.com/guides/connections-and-tokens/internal-connections
- Version: every request sends `Notion-Version: 2025-09-03`.
  - This version splits a database into a container (`/v1/databases`) and its data sources (`/v1/data_sources`). The property schema lives on the data source.
  - **Why not `2026-12-01`, the latest:** on 2026-12-01, Search and Query a data source return only the title property unless `filter_properties` names the others. Syncing every page's status would then need one Retrieve page call per page. At 3 requests a second, a 3,000-page workspace would take about 17 extra minutes per resync. On 2025-09-03 they return all properties.
  - Moving to a newer version is a matter of `NOTION_VERSION` plus that per-page fetch.
  - Source: https://developers.notion.com/guides/get-started/upgrade-guide-2026-12-01
- Pagination: cursor based, with `start_cursor` and `page_size` (max 100) in, and `results`, `has_more` and `next_cursor` out. GET endpoints take these as query params; Search and Query a data source take them in the POST body. Source: https://developers.notion.com/reference/pagination
- Rate limits:
  - 180 requests a minute per connection (an average of 3 a second); 600 a minute on Business and Enterprise.
  - 429 `rate_limited` comes with `Retry-After` in seconds. Ocean's HTTP client retries 429 and honours `Retry-After`.
  - The client also paces itself to 3 requests a second, with at most 3 in flight (`clients/rate_limiter.py`).
  - Source: https://developers.notion.com/reference/request-limits
- Errors: `{"object":"error","status":...,"code":...,"message":...}`.
  - 404 `object_not_found` means the object was deleted or isn't shared with the connection: the client returns `{}`.
  - 403 `restricted_resource` means a capability is missing: the client raises `MissingCapabilityError` naming the capability.
  - Source: https://developers.notion.com/reference/status-codes
- Webhooks: supported; see [Live events](#live-events).

### Resources (sync kinds)

| Kind | List endpoint | Get-one endpoint | Parent | Notes |
|---|---|---|---|---|
| user | GET /users | GET /users/{id} | none | Members and bots; guests aren't listed |
| database | via data sources' `parent.database_id` | GET /databases/{id} | page or workspace | Search can't return databases on 2025-09-03 |
| data-source | POST /search `{"filter":{"value":"data_source"}}` | GET /data_sources/{id} | database | Search returns the full property schema |
| page | POST /search `{"filter":{"value":"page"}}`, or POST /data_sources/{id}/query per selected data source | GET /pages/{id} | data source, page, workspace or block | Properties include status |
| comment | GET /comments?block_id={page id}, per page | GET /comments/{id} | page | Open comments only; resolved comments aren't in the API |

### Permissions / capabilities

| Kind / feature | Capability | Required? |
|---|---|---|
| database, data-source, page | Read content | yes |
| comment, comment live events | Read comments | for the comment kind |
| user | Read user information (with emails for `email`) | for the user kind |

The connection only sees pages and databases shared with it, and their children. Source: https://developers.notion.com/reference/capabilities

### Data formats

- Timestamps: ISO 8601 (`2026-12-21T10:00:00.000Z`).
- Rich text: arrays of `{plain_text, ...}`; mappings join the `plain_text` values.
- Status property value: `{"type":"status","status":{"id","name","color"} | null}`.

## Kind notes

### page

- The default lists every page shared with the connection through Search. Notion's docs warn that Search isn't a complete inventory, because its index lags.
- `dataSourceIds` on the selector switches to querying those data sources, which is exact.
- Trashed pages are dropped.
- The default mapping's `status` is the first property of type `status`.

### database

- On 2025-09-03, Search returns pages and data sources, not databases.
- Databases are therefore discovered from the data sources' `parent.database_id`, each retrieved once.
- A database object has no `created_by` or `last_edited_by` on this version (verified against the live API); authorship lives on the data source and its pages.

### comment

- One call per page, which is the costliest kind. `dataSourceIds` narrows it.
- Each comment gets `__page_id`: the page it was listed for, or on live events its own `parent.page_id`. The webhook payload's `page_id` is never trusted.

## Live events

- Path: `POST <base url>/integration/webhook`, for every event.
- Subscription:
  - It's created only in the Notion UI, on the connection's Webhooks tab. There's no API.
  - The URL must be public HTTPS; Notion can't reach localhost.
  - Notion then POSTs `{"verification_token": "..."}` once. The integration logs it, and you paste it into Notion's Verify dialog.
  - Source: https://developers.notion.com/reference/webhooks
- Signature:
  - Header: `X-Notion-Signature: sha256=<hex HMAC-SHA256 of the raw body, keyed by the verification token>`.
  - Anyone can send a verification request, so every token that arrives during setup is a candidate (the newest 10 are kept). Notion signs events only after the subscription is verified, with its own token, so the integration adopts the candidate that the first signed event verifies with. Live events are rejected until then; only verification requests are accepted without a signature.
  - On the hosted runtime it then stores the adopted token as the org secret `_<IDENTIFIER>_<TYPE>_WEBHOOK_VERIFICATION_TOKEN` and patches `integrationSpec.notionWebhookVerificationToken` to point at it, as `claude-managed-agents` does for its signing secret. Port then rolls the pod: the secret mapping is part of the pod template, and the `fetch-secrets` init container reads org secrets only at start. The new pod runs a resync on start.
  - Self-hosted, the adopted token lives in memory only, so `notionWebhookVerificationToken` must be set before a restart.
  - The token is the signing secret, so tokens are logged only during setup, while none is in use. Once one is in use, a new token is neither logged nor adopted, so a forged verification request can't replace it.
- Payloads carry ids only ("use the event as a signal"), so every event is re-fetched.

| Event | Kind | Action |
|---|---|---|
| page.created, .content_updated, .properties_updated, .moved, .undeleted, .locked, .unlocked | page | re-fetch, upsert |
| page.permissions_updated | page | re-fetch; delete if the connection lost access (404) |
| page.deleted | page | re-fetch; delete if 404 or `in_trash` |
| data_source.created, .schema_updated, .content_updated, .moved, .undeleted, .deleted | data-source | re-fetch, upsert or delete |
| data_source.created, .moved, .deleted, .undeleted | database | re-fetch the parent database named in `data.parent` (its `data_sources` changed). `.moved` names only the new parent, so the old one is corrected at the next resync |
| database.created, .moved, .undeleted, .deleted (and .content_updated, .schema_updated on older versions) | database | re-fetch, upsert or delete |
| database.created, .undeleted | data-source | upsert the database's data sources: Notion sends no data_source.created for a new database (verified live) |
| view.\*, file_upload.\*, any other type | none | acknowledged and ignored, so Notion doesn't retry |
| comment.created, .updated, .deleted | comment | re-fetch; upsert, delete if gone. Inline (block) comments only with `includeInlineComments`; their page is found by following the block's parents |

- Delivery:
  - Aggregated events (content, moved, deleted) arrive about a minute late.
  - Ordering isn't guaranteed.
  - Failed deliveries are retried up to 8 times.
  - Events only fire for objects the connection can access.
  - Source: https://developers.notion.com/reference/webhooks-events-delivery
- Users have no events, so they're synced on resync only.
- **Resolving a comment sends no event** (verified live, December 2026: no delivery within 2 minutes). `GET /comments?block_id=` stops listing it at once, but `GET /comments/{id}` still returns it with no resolved flag. A resolved comment therefore stays in Port until the next resync. Anything that gates on "no open comments" should list the page's comments from Notion at decision time, or run resyncs often enough.

## OAuth installations (hosted)

- Port owns one public Notion connection (OAuth). Each Port installation is one authorization: `owner=user`, and the user picks pages in Notion's consent screen.
- Token: `POST https://api.notion.com/v1/oauth/token` with HTTP Basic client credentials. The response has `access_token`, `refresh_token`, `bot_id`, `workspace_id`, `workspace_name`, and no `expires_in` (verified live, December 2026).
- Refresh: `grant_type=refresh_token`. Notion **rotates the refresh token** on every refresh, and the old access token keeps working (verified live). Port's oauth-service stores the new refresh token each time and writes the new access token to the file at `oauth_access_token_file_path`. `NotionClient` reads that file on every request and on a 401 retry, so a refresh needs no restart.
- Live events:
  - A public connection has one webhook subscription for all of its workspaces, signed with one token. Events carry `workspace_id` and, on public connections, `accessible_by` (the bots and users that can see the object).
  - Port's oauth-service receives them at one URL, checks the app signature, finds the installations of that workspace whose bot is in `accessible_by`, and forwards the unchanged body to each installation's live-events URL, re-signed with a per-installation secret (`HMAC-SHA256(signing key, "notion-webhook:<org>:<installation>")`).
  - Port puts that secret in `notionWebhookVerificationToken` and the workspace in `notionWorkspaceId` through the spec's `oauthConfiguration`. The integration checks the signature as usual and also drops events from any other workspace.
  - So an installation never sees the app-wide token, and a token leaked from one installation can't sign events for another.
  - In OAuth mode the integration ignores verification requests: it neither logs nor stores their token.
  - The app's one-time verification token goes to Port's oauth-service, which stores it for a Port admin instead of logging it.
- Verified live (December 2026) through a local run of oauth-service's router and Ocean in OAuth mode: a comment reached Port in 5.8 s, a status change in 2.9 s, and an event signed with the app-wide token and posted straight to the integration was rejected.

## Incomplete results

- Search, Query a data source and List comments can end a listing with `has_more: false` and `request_status: {"type": "incomplete", "incomplete_reason": "query_result_limit_reached"}`, for example at Query's 10,000-row cap.
- The client raises `IncompleteResultError` on such a page, so the kind fails instead of Ocean deleting what's missing from Port. Narrow the resource with `dataSourceIds`.
- Source: https://developers.notion.com/reference/query-a-data-source

## Open questions

- `GET /comments?block_id=<page>` returns only the page's own discussion, not comments on its blocks (checked against the API). With `includeInlineComments`, the resync walks the page's blocks (`GET /blocks/{id}/children`, recursively, skipping child pages and databases) and lists comments per block: one call per block. Live events follow the same switch, so a resync never deletes what a webhook added.
