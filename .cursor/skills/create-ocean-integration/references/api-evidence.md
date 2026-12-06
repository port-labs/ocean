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
6. Commit the filled record to `integrations/<name>/KNOWLEDGE.md` as soon as that directory exists (right after `make new`). Keep it updated through implementation.

## Template (`KNOWLEDGE.md`)

Store vendor facts in **`integrations/<name>/KNOWLEDGE.md`** at the integration root (committed to the repo). This file is the source of truth for humans and agents working on the integration; implementation code should trace back to it. Keep it short and to the point.

Filled example: [`integrations/factory-ai/KNOWLEDGE.md`](../../../../integrations/factory-ai/KNOWLEDGE.md).

Use the structure below. Add sections such as **Actions** or **Kind notes** when the integration has them (see the factory-ai example). Record implementation decisions and trade-offs in **Integration-wide** or the relevant **Kind notes** section.

```markdown
# <Service> integration knowledge

## Docs

- <primary API reference URL>
- <OpenAPI / Postman / changelog, if any>

## Integration-wide

- Base URL: `<default>` (what the customer configures in spec — host only vs includes `/v1`; regional / self-hosted variants)
- App host (deep links): `<https://app.service.com>` or "none"
- Auth: <method, header, token shape, expiry / refresh> — Source: <link>
- Pagination (default pattern): <type, params, max page size, next-page indicator> — Source: <link>
- Rate limits: <limits, headers, behaviour on 429> — Source: <link>
- Webhooks: <supported or resync-only; signature + registration> — Source: <link>
- Error envelope: <shape if documented>

### Resources (sync kinds)

| Kind | List endpoint | Get-one endpoint | Parent | Notes |
|---|---|---|---|---|
| project | GET /projects | GET /projects/{id} | none | |

### Permissions / scopes

| Kind / feature | Scope | Required? |
|---|---|---|
| project | projects:read | yes |
| issue | issues:read | yes |
| project enrichment "members" | members:read | only if enabled |

Source: <link>

### Data formats

- Timestamps: <ISO8601 | epoch ms>
- Enums: <field: value1, value2, ...>

## Kind notes

### <kind>

- <pagination, filters, identifier field, relations on payload, exporter soft-fail rules, …>

## Actions (if any)

### <action_name>

- <method path, inputs, async behaviour, partition key, …>

## Open questions

- <anything marked UNKNOWN above>
```

## Where the evidence goes

| Evidence in `KNOWLEDGE.md` | Used in |
|---|---|
| Auth, base URL, error codes | [clients-and-auth.md](clients-and-auth.md) |
| Pagination | `send_paginated_request` in the client, see [pagination-patterns.md](pagination-patterns.md) |
| Rate limits | The client's limiter, see [rate-limiting-patterns.md](rate-limiting-patterns.md) |
| Resources and parents | `kinds.py`, exporters and the registry, see [exporters-and-registry.md](exporters-and-registry.md) |
| Scopes | `probe_permissions`, 403 messages and the docs prerequisites |
| Response shape and data formats | Blueprints, mappings and `.port/examples`, see [port-config.md](port-config.md) |
| Webhook events | Each kind's `live_events.py`, see [webhook-patterns.md](webhook-patterns.md) |
