# JFrog

Syncs the JFrog Platform into Port: projects, repositories, builds, Docker tags, artifacts and Xray vulnerabilities. Port stays up to date through JFrog webhook subscriptions that the integration creates and maintains itself.

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/) *Replace this link with a link to this integration's documentation*

#### Develop & improve the integration - [Ocean integration development documentation](https://docs.port.io/context-lake/ingestion/ingest-data-into-port/custom-integration/custom-coded-ocean-integration/overview/)

## How data is fetched

Every kind is read in bulk, so the number of API calls does not grow with the number of entities:

| Kind | Blueprint | API | Calls per resync |
|---|---|---|---|
| `project` | `jfrogProject` | `GET /access/api/v1/projects` | 1 (+2 per project with the `members` enrichment) |
| `repository` | `jfrogRepository` | `repositories`, `storageinfo` | 2 |
| `build` | `jfrogBuild` | AQL `builds.find` + `build.promotions.find` | 1 per 1,000 runs + 1 per 1,000 promotions (+1 per build with the `vcs` enrichment) |
| `docker-tag` | `jfrogDockerTag` | AQL `properties.find` on manifests + `GET /xray/api/v1/artifacts` | Per Docker repository: 1 per 1,000 properties + 1 per 1,000 Xray artifacts |
| `artifact` | `jfrogArtifact` | AQL `items.find` | 1 per 1,000 files |
| `vulnerability` | `jfrogVulnerability` | `GET /xray/api/v1/artifacts` + `POST /xray/api/v1/summary/artifact` | 1 per Docker repository + 1 per 2 tags with issues of the selected severities |

Identifiers:

- build: `{buildInfoRepo}/{name}`, e.g. `payments-build-info/ledger-service`, so builds with the same name in two projects don't collide;
- Docker tag: `{repo}/{image}:{tag}`;
- artifact: `{repo}/{path}/{name}`;
- vulnerability: `{repo}/{image}:{tag}/{xrayIssueId}`. There is one entity per Docker tag and Xray issue, and the affected components are listed in `components`.

Vulnerabilities come from the scan results Xray already holds; nothing is rescanned. Xray's issue counts per tag tell which tags have issues of the selected severities, and only those are looked up.

## Prerequisites

A JFrog [access token](https://jfrog.com/help/r/jfrog-platform-administration-documentation/access-tokens). An admin-scoped token covers everything. With less access, each kind syncs what the token can read:

| Data | Needs |
|---|---|
| Projects and members | Platform admin (a Project Admin sees only their projects) |
| Repository project and size | Admin (`storageinfo`); without it, repositories sync without these fields, and Docker tags, artifacts and vulnerabilities without their project |
| Artifacts, Docker tags, builds | Read on the repositories and build-info repositories |
| Vulnerabilities | Read on the Docker repositories (Xray data of what the token can read) |
| Webhook subscriptions | Admin or the "Manage Webhooks" role; `build` and `xray_scan_status` events need admin. With `webhookProjects`, a Project Admin token is enough. |

## Configuration

| Field | Description |
|---|---|
| `jfrogHostUrl` | Platform URL, e.g. `https://acme.jfrog.io`. |
| `jfrogAccessToken` | Access token, sent as `Authorization: Bearer <token>`. |
| `webhookSecret` | Secret set on the subscriptions. JFrog signs each event with it (`X-JFrog-Event-Auth`, HMAC-SHA256 of the body), and unsigned or mismatched events are rejected. |
| `manageWebhooks` | Default `true`. Set it to `false` to manage subscriptions yourself. |
| `webhookProjects` | Subscribe per project instead of org-wide. Xray scan events are only available org-wide. |

## Selectors

| Kind | Selector | Default |
|---|---|---|
| `project` | `enrichments` (`members`) | `[]` |
| `build` | `lookbackDays`, `enrichments` (`vcs`) | `90`, `[]` |
| `docker-tag` | `includeRemoteCache`, `repositories` | `false`, all Docker repositories |
| `artifact` | `modifiedSinceDays`, `repositories` | `30`, every local and federated repository except Docker |
| `vulnerability` | `severities`, `repositories` | `[Critical, High]`, all local and federated Docker repositories |

Enrichments are off by default. Each one adds API calls, listed in the table above; a failing enrichment is logged and the entities sync without it.

## Live events

On startup, when `OCEAN__BASE_URL` is set, the integration reconciles its subscriptions with the [Event Service API](https://docs.jfrog.com/integrations/reference/getwebhooksubscriptions):

- It creates subscriptions that are missing.
- It updates changed subscriptions (a fingerprint in the description detects secret rotation).
- It deletes the ones it owns that are no longer wanted.

| Subscription | Events | Updates |
|---|---|---|
| `port-ocean-{id}-artifact` | `deployed`, `deleted`, `moved`, `copied` | `artifact` |
| `port-ocean-{id}-docker` | `pushed`, `deleted`, `promoted` | `docker-tag` |
| `port-ocean-{id}-build` | `uploaded`, `deleted`, `promoted` | `build` |
| `port-ocean-{id}-xray-scan` | `done` | `docker-tag` issue counts and the tag's `vulnerability` entities |

Each event re-reads the changed resource from JFrog, so live updates and resyncs produce the same entities. A scan event upserts the tag's current vulnerabilities; ones the new scan no longer reports are removed on the next resync. A vulnerability requires its Docker tag, so with `deleteDependentEntities` Port deletes a tag's vulnerabilities together with the tag.

JFrog's SSRF protection rejects webhook URLs that don't resolve publicly. For local development, expose the integration with a tunnel such as ngrok and set `OCEAN__BASE_URL` to the tunnel URL.

## Development

Vendor API facts and the decisions built on them are in [KNOWLEDGE.md](KNOWLEDGE.md). Adding a kind means a folder under `jfrog/core/exporters/`, a selector and resource config in `jfrog/config/`, and one entry in `jfrog/core/registry.py`; `main.py` doesn't change.

```bash
make install
cp .env.example .env   # fill in Port and JFrog credentials
make run
make test
```
