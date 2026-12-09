# JFrog integration knowledge

## Docs

- [Access tokens](https://jfrog.com/help/r/jfrog-platform-administration-documentation/access-tokens)
- [Event Service subscriptions API](https://docs.jfrog.com/integrations/reference/getwebhooksubscriptions)
- [Webhook event types and payloads](https://jfrog.com/help/r/jfrog-platform-administration-documentation/event-types)

## Integration-wide

- Base URL: the platform origin, e.g. `https://acme.jfrog.io` (`jfrogHostUrl`). Every service hangs off it: Artifactory `artifactory/api`, Access `access/api`, Xray `xray/api`, Event Service `event/api`. A trailing path such as `/artifactory` is dropped (`resolve_host_url`).
- Auth: one access token for every service, `Authorization: Bearer <token>`. `401` means a bad token and fails the resync; `403` means a missing permission and fails only that kind.
- Pagination, AQL (`POST artifactory/api/search/aql`, body `text/plain`): `.offset(n).limit(m)` with a `.sort(...)` on fields that order rows uniquely, otherwise pages are unstable. Page size 1,000. Limit/offset count joined rows, so never page a query that includes `property.*`. The query text must be shorter than 6,000 characters, so repository lists go in chunks of 50 (`$or` of equalities, since AQL has no `$in`).
- Pagination, Xray lists (`GET xray/api/v1/artifacts`): `num_of_rows` and `offset`. The response carries the next `offset`, which is `-1` on the last page (verified live). `search=` filters by path; `repo_path=` is ignored (verified live).
- Rate limits: not documented for these endpoints. Concurrency is capped at 10 requests in the client; Ocean's `OceanAsyncClient` retries 429 and 5xx.
- Webhooks: Event Service subscriptions, one domain per subscription, managed by the integration on start (see Live events). Signature: `X-JFrog-Event-Auth` is the hex HMAC-SHA256 of the raw body with the subscription secret. JFrog's SSRF protection rejects URLs that don't resolve publicly.
- Errors: Artifactory and Access return `{"errors": [{"status", "message"}]}`; the client keeps the first 300 characters of the body in the error.

### Resources (sync kinds)

| Kind | List | Get-one (live events) | Parent | Notes |
|---|---|---|---|---|
| project | `GET access/api/v1/projects` | `GET access/api/v1/projects/{key}` | none | Not paginated |
| repository | `GET artifactory/api/repositories` + `GET artifactory/api/storageinfo` | none | project | Not paginated; joined on the key |
| build | AQL `builds.find` + `build.promotions.find` | the same AQL filtered by name and repo | project (from the build-info repo) | One entity per build name, from its runs |
| docker-tag | AQL `properties.find` on `*manifest.json` + Xray artifacts | the same AQL filtered by repo and path | repository, build | One repository at a time |
| artifact | AQL `items.find` | the same AQL filtered by repo, path and name | repository | Local and federated, non-Docker |
| vulnerability | Xray artifacts + `POST xray/api/v1/summary/artifact` | summary of one tag | docker-tag | One entity per tag and Xray issue |

### Permissions

| Kind / feature | Needs | Required? |
|---|---|---|
| project | Platform admin (a Project Admin sees only their projects) | yes |
| project enrichment `members` | Admin or Project Admin of the project | only if enabled |
| repository | Read on the repositories; `storageinfo` needs admin | storageinfo optional: without it repositories sync without project, file count and size |
| build | Read on the build-info repositories | yes |
| build enrichment `vcs` | Read on the build-info repositories | only if enabled |
| docker-tag, artifact | Read on the repositories | yes; Xray data is optional for docker-tag |
| vulnerability | Read on the Docker repositories, indexed by Xray | yes; a 403 fails the kind instead of deleting entities |
| webhook subscriptions | Admin or the Manage Webhooks role; `build` and `xray_scan_status` need admin; Project Admin with `webhookProjects` | optional |

The 403 message names the endpoint and the permission (`REQUIRED_PERMISSIONS` in `helpers/constants.py`).

### Data formats

- Timestamps: ISO 8601 in AQL and Xray. Access `created` is epoch milliseconds.
- `storageinfo` reports repositories outside any project as project `default`.
- A remote repository's files and project are under its `<key>-cache` entry.
- Severities: `Critical`, `High`, `Medium`, `Low`, `Unknown` (lower-case keys in Xray `sec_issues` counts).

## Kind notes

### build

- Runs are sorted by repo, name, number and started, so one build's runs arrive together and are folded one build at a time.
- Promotions are sorted by `created`, so the last promotion of the latest run is the build's status.
- A project's builds live in `<project>-build-info`; others in `artifactory-build-info`. Project keys contain no hyphen.

### docker-tag

- `*manifest.json` matches both `manifest.json` and multi-arch `list.manifest.json`. Child manifests of a multi-arch image sit in `sha256:...` folders and are not tags.
- Xray data is keyed by `repo_full_path` (`repo/image/tag/manifest.json`), the same path AQL gives (verified live, multi-arch included). Without Xray access, tags sync without `__xray`.

### vulnerability

- Only tags whose Xray counts include a wanted severity are summarised; an empty `severities` means every severity.
- A summary is about 1 MB per image, so a request asks for 2 paths. Unscanned paths come back in `errors` with HTTP 200.
- Xray data changes all the time, so counts drift between runs.

## Live events

| Subscription key | Domain | Events | Kinds |
|---|---|---|---|
| `port-ocean-{id}-artifact` | `artifact` | `deployed`, `deleted`, `moved`, `copied` | artifact |
| `port-ocean-{id}-docker` | `docker` | `pushed`, `deleted`, `promoted` | docker-tag |
| `port-ocean-{id}-build` | `build` | `uploaded`, `deleted`, `promoted` | build |
| `port-ocean-{id}-xray-scan` | `xray_scan_status` (org scope only) | `done` | docker-tag, vulnerability |

Declared in each kind's `live_events.py`. A fingerprint of the subscription body in its description detects changes such as a rotated secret, because JFrog never returns the secret.

## Open questions

- Rate limits for JFrog Cloud API endpoints are not documented.
