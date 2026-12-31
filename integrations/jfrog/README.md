# JFrog

Syncs the JFrog Platform into Port: projects, repositories and artifacts. Artifacts stay up to date through a JFrog webhook subscription that the integration creates and maintains itself.

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/) *Replace this link with a link to this integration's documentation*

#### Develop & improve the integration - [Ocean integration development documentation](https://docs.port.io/context-lake/ingestion/ingest-data-into-port/custom-integration/custom-coded-ocean-integration/overview/)

## How data is fetched

Every kind is read in bulk, so the number of API calls does not grow with the number of entities:

| Kind | Blueprint | API | Calls per resync |
|---|---|---|---|
| `project` | `jfrogProject` | `GET /access/api/v1/projects` | 1 (+2 per project with the `members` enrichment) |
| `repository` | `jfrogRepository` | `repositories`, `storageinfo` | 2 |
| `artifact` | `jfrogArtifact` | AQL `items.find` | 1 per 1,000 files |

Identifiers:

- artifact: `{repo}/{path}/{name}`.


## Prerequisites

A JFrog [access token](https://jfrog.com/help/r/jfrog-platform-administration-documentation/access-tokens). An admin-scoped token covers everything. With less access, each kind syncs what the token can read:

| Data | Needs |
|---|---|
| Projects and members | Platform admin (a Project Admin sees only their projects) |
| Repository project and size | Admin (`storageinfo`); without it, repositories sync without these fields |
| Artifacts | Read on the repositories |
| Webhook subscriptions | Admin or the "Manage Webhooks" role. With `webhookProjects`, a Project Admin token is enough. |

## Configuration

| Field | Description |
|---|---|
| `jfrogHostUrl` | Platform URL, e.g. `https://acme.jfrog.io`. |
| `jfrogAccessToken` | Access token, sent as `Authorization: Bearer <token>`. |
| `webhookSecret` | Secret set on the subscriptions. JFrog signs each event with it (`X-JFrog-Event-Auth`, HMAC-SHA256 of the body), and unsigned or mismatched events are rejected. |
| `manageWebhooks` | Default `true`. Set it to `false` to manage subscriptions yourself. |
| `webhookProjects` | Subscribe per project instead of org-wide. |

## Selectors

| Kind | Selector | Default |
|---|---|---|
| `project` | `enrichments` (`members`) | `[]` |
| `artifact` | `modifiedSinceDays`, `repositories` | `30`, every local and federated repository except Docker |

Enrichments are off by default. Each one adds API calls, listed in the table above; a failing enrichment is logged and the entities sync without it.

## Live events

On startup, when `OCEAN__BASE_URL` is set, the integration reconciles its subscriptions with the [Event Service API](https://docs.jfrog.com/integrations/reference/getwebhooksubscriptions):

- It creates subscriptions that are missing.
- It updates changed subscriptions (a fingerprint in the description detects secret rotation).
- It deletes the ones it owns that are no longer wanted.

| Subscription | Events | Updates |
|---|---|---|
| `port-ocean-{id}-artifact` | `deployed`, `deleted`, `moved`, `copied` | `artifact` |

Each event re-reads the changed resource from JFrog, so live updates and resyncs produce the same entities.

JFrog's SSRF protection rejects webhook URLs that don't resolve publicly. For local development, expose the integration with a tunnel such as ngrok and set `OCEAN__BASE_URL` to the tunnel URL.

## Development

Vendor API facts and the decisions built on them are in [KNOWLEDGE.md](KNOWLEDGE.md). Adding a kind means a folder under `jfrog/core/exporters/`, a selector and resource config in `jfrog/config/`, and one entry in `jfrog/core/registry.py`; `main.py` doesn't change.

```bash
make install
cp .env.example .env   # fill in Port and JFrog credentials
make run
make test
```
