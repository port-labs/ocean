# API evidence

Record what the vendor's official docs say before you write any code. Every value in the client, exporters, `spec.json` and blueprints should trace back to a line in this record. When something is guessed, the integration breaks in ways that are hard to debug.

## Verify, don't assume

| Topic | Don't assume | Verify from the vendor's docs |
|---|---|---|
| Base URL | The URL format or version path | The exact base URL and API version, plus any regional or self-hosted variants |
| Authentication | The header format or token type | The auth method (Bearer, API key header name, Basic, OAuth2 flow) and how tokens expire |
| Pagination | Cursor or offset, parameter names | The mechanism, page size parameter, maximum page size and next-page indicator |
| Rate limits | Request or concurrency limits | Requests per window, burst and concurrency limits, rate-limit headers, `Retry-After` |
| Response shape | Field names, nesting | The exact JSON from the API reference or a real call |
| Permissions | Required scopes | The minimum scopes per endpoint (least privilege) |
| Data types | Date formats, enums | ISO8601 or epoch (s or ms), and the full list of enum values |
| Webhooks | Event names, payload | Event types, payload shape and how signatures are verified |

## How to gather it

1. Search for `<service> API reference` and `<service> developer docs`. Prefer the vendor's own docs over blogs or SDK source.
2. Find the pages for authentication, pagination, rate limits, permissions or scopes, and webhooks.
3. Fill in the template below and link the source for every entry.
4. If the user has credentials, confirm response shapes with a real call. Save trimmed payloads to `.port/examples/<kind>/a.json` (see [port-config.md](port-config.md#examples)).
5. Write `UNKNOWN` for anything the docs don't cover, and ask the user. Don't fill the gap with a guess.

## Template

Keep this record in the PR description, or share it with the user before you start implementing. Don't commit it to the integration.

```markdown
## API evidence: <Service>

### Base URL
- Default: <https://api.service.com/v1>
- Variants: <regional / self-hosted URL pattern, or "none">
- Source: <link>

### Authentication
- Method: <Bearer token | API key header | Basic | OAuth2 client credentials>
- Header: <Authorization: Bearer <token> | X-API-Key: <key>>
- Token lifetime / refresh: <never expires | expires in N s, refresh via POST /oauth/token>
- Source: <link>

### Pagination
- Type: <offset | page number | cursor | Link header>
- Page size param: <limit | per_page | pageSize>, max <N>
- Next-page indicator: <next cursor field | hasMore | Link rel="next" | empty page>
- Source: <link>

### Rate limits
- Overall: <N requests per minute/hour, per token or per org>
- Concurrency: <N simultaneous requests, or "not documented">
- Headers: <X-RateLimit-Remaining, X-RateLimit-Reset, Retry-After>
- Behaviour on limit: <429 + Retry-After | 403 with message>
- Source: <link>

### Resources
| Kind | List endpoint | Get-one endpoint | Parent | Notes |
|---|---|---|---|---|
| project | GET /projects | GET /projects/{id} | none | |
| issue | GET /projects/{id}/issues | GET /issues/{id} | project | |

### Permissions / scopes
| Kind / feature | Scope | Required? |
|---|---|---|
| project | projects:read | yes |
| issue | issues:read | yes |
| project enrichment "members" | members:read | only if enabled |
- Source: <link>

### Data formats
- Timestamps: <ISO8601 | epoch ms>
- Enums: <field: value1, value2, ...>

### Webhooks (if supported)
- Signature: <HMAC-SHA256 of raw body in X-Signature header, secret = ...>
- Registration: <manual in UI | API POST /webhooks>
| Event | Kind | Action |
|---|---|---|
| project.created | project | upsert |
| project.deleted | project | delete |
- Source: <link>

### Open questions
- <anything marked UNKNOWN above>
```

## Where the evidence goes

| Evidence | Used in |
|---|---|
| Auth, base URL, error codes | [clients-and-auth.md](clients-and-auth.md) |
| Pagination | `send_paginated_request` in the client, see [pagination-patterns.md](pagination-patterns.md) |
| Rate limits | The client's limiter, see [rate-limiting-patterns.md](rate-limiting-patterns.md) |
| Resources and parents | `kinds.py`, exporters and the registry, see [exporters-and-registry.md](exporters-and-registry.md) |
| Scopes | `probe_permissions`, 403 messages and the docs prerequisites |
| Response shape and data formats | Blueprints, mappings and `.port/examples`, see [port-config.md](port-config.md) |
| Webhook events | Each kind's `live_events.py`, see [webhook-patterns.md](webhook-patterns.md) |
