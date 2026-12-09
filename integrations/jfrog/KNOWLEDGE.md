# JFrog integration knowledge

## Docs

- [Access tokens](https://jfrog.com/help/r/jfrog-platform-administration-documentation/access-tokens)
- [Event Service subscriptions API](https://docs.jfrog.com/integrations/reference/getwebhooksubscriptions)
- [Webhook event types and payloads](https://jfrog.com/help/r/jfrog-platform-administration-documentation/event-types)

## Integration-wide

- Base URL: the platform origin, e.g. `https://acme.jfrog.io` (`jfrogHostUrl`). Every service hangs off it: Artifactory `artifactory/api`, Access `access/api`, Event Service `event/api`. A trailing path such as `/artifactory` is dropped (`resolve_host_url`).
- Auth: one access token for every service, `Authorization: Bearer <token>`. `401` means a bad token and fails the resync; `403` means a missing permission and fails only that kind.
- Pagination, AQL (`POST artifactory/api/search/aql`, body `text/plain`): `.offset(n).limit(m)` with a `.sort(...)` on fields that order rows uniquely, otherwise pages are unstable. Page size 1,000. Limit/offset count joined rows, so never page a query that includes `property.*`. The query text must be shorter than 6,000 characters, so repository lists go in chunks of 50 (`$or` of equalities, since AQL has no `$in`).
- Rate limits: not documented for these endpoints. Concurrency is capped at 10 requests in the client; Ocean's `OceanAsyncClient` retries 429 and 5xx.
- Webhooks: Event Service subscriptions, one domain per subscription, managed by the integration on start (see Live events). Signature: `X-JFrog-Event-Auth` is the hex HMAC-SHA256 of the raw body with the subscription secret. JFrog's SSRF protection rejects URLs that don't resolve publicly.
- Errors: Artifactory and Access return `{"errors": [{"status", "message"}]}`; the client keeps the first 300 characters of the body in the error.

### Resources (sync kinds)

| Kind | List | Get-one (live events) | Parent | Notes |
|---|---|---|---|---|
| project | `GET access/api/v1/projects` | `GET access/api/v1/projects/{key}` | none | Not paginated |
| repository | `GET artifactory/api/repositories` + `GET artifactory/api/storageinfo` | none | project | Not paginated; joined on the key |
| artifact | AQL `items.find` | the same AQL filtered by repo, path and name | repository | Local and federated, non-Docker |

### Permissions

| Kind / feature | Needs | Required? |
|---|---|---|
| project | Platform admin (a Project Admin sees only their projects) | yes |
| project enrichment `members` | Admin or Project Admin of the project | only if enabled |
| repository | Read on the repositories; `storageinfo` needs admin | storageinfo optional: without it repositories sync without project, file count and size |
| artifact | Read on the repositories | yes |
| webhook subscriptions | Admin or the Manage Webhooks role; Project Admin with `webhookProjects` | optional |

The 403 message names the endpoint and the permission (`REQUIRED_PERMISSIONS` in `helpers/constants.py`).

### Data formats

- Timestamps: ISO 8601 in AQL. Access `created` is epoch milliseconds.
- `storageinfo` reports repositories outside any project as project `default`.
- A remote repository's files and project are under its `<key>-cache` entry.

## Live events

| Subscription key | Domain | Events | Kinds |
|---|---|---|---|
| `port-ocean-{id}-artifact` | `artifact` | `deployed`, `deleted`, `moved`, `copied` | artifact |

Declared in each kind's `live_events.py`. A fingerprint of the subscription body in its description detects changes such as a rotated secret, because JFrog never returns the secret.

## Open questions

- Rate limits for JFrog Cloud API endpoints are not documented.
