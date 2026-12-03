# Contributing to Ocean - cursor-cloud-agents

## Running locally

```bash
cd integrations/cursor-cloud-agents
make install
cp .env.example .env
# fill in OCEAN__PORT__CLIENT_ID, OCEAN__PORT__CLIENT_SECRET,
# OCEAN__INTEGRATION__CONFIG__CURSOR_API_KEY, and
# OCEAN__INTEGRATION__CONFIG__WEBHOOK_SIGNING_SECRET (required for v0 reportCompletion)
make run
```

## Gotchas

- Cursor's create endpoints (`POST /v0/agents`, `POST /v1/agents`) always require a `prompt` and immediately launch a run - there is no config-only create. `create_agent` therefore launches the first run and starts billing immediately.
- `apiVersion` on `create_agent` selects the Cursor create endpoint (`v0` or `v1`, default `v1`). `reportCompletion` only applies on **v0 create** - it attaches a webhook and leaves the Port run `IN_PROGRESS` until Cursor calls back (`FINISHED`/`ERROR`). On **v1 create**, `reportCompletion` is rejected (v1 has no webhooks) and the Port run always completes immediately after launch.
- `trigger_agent` always calls `POST /v1/agents/{id}/runs`. `reportCompletion` on trigger only keeps the Port run `IN_PROGRESS` when the agent already has a webhook registered (v0 create with `reportCompletion: true` and `OCEAN__BASE_URL`).
- `cancel_agent` on v1 calls `POST /v1/agents/{id}/runs/{runId}/cancel` (defaults `runId` from Get Agent's `latestRunId`). On v0 it calls `POST /v0/agents/{id}/stop`. After a successful cancel/stop it best-effort completes in-progress `create_agent` / `trigger_agent` Port runs that were left open via `reportCompletion` (lookup by Cursor run id or agent id on `externalRunId`), since v0 cancel may not emit a terminal webhook.
- Optionally configure `webhookSigningSecret` to sign outgoing v0 webhooks and verify incoming callbacks. When unset, signature verification is skipped. When set, that value is sent to Cursor as the webhook secret (must be at least 32 characters) and used to verify `X-Webhook-Signature`. The callback URL is static (`/integration/webhook`).
- Webhook payloads carry no run-specific id. The processor resolves the completing Cursor run from the first page of List Runs at or before the webhook timestamp, then finds the in-progress Port run by Cursor run id (`trigger_agent`) or agent id (`create_agent`) via `externalRunId`.
- Cursor's Cloud Agents API rate limits aren't exposed via response headers. Backoff on `429`/`5xx` applies to GETs via Ocean's default RetryTransport. POST create/trigger calls are not retried (POST is excluded from default retryable methods) because Cursor may already have created the agent/run when a timeout occurs.
- HTTP timeouts follow Ocean's `client_timeout` (default 60s), not a hard-coded 30s.
- When `enablePortMcp` is `true` on `create_agent` or `trigger_agent`, the integration injects an HTTP `mcpServers` entry named `port` (EU/US URL from Ocean `port.mcp_url`) with `Authorization: Bearer <portAccessToken>` from the workflow node's `executionIdentity`. User-defined `config.mcpServers` entries are kept; a user entry named `port` is replaced. The bearer is sent only to Cursor's API, not written to Port run outputs.
