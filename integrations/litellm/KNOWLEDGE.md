# LiteLLM integration knowledge

Verified against a local LiteLLM proxy **1.113.1** (`GET /openapi.json`) and the proxy routes below. Official docs are linked where they exist. Items the docs do not specify are marked `UNKNOWN`.

## Docs

- [LiteLLM proxy virtual keys](https://docs.litellm.ai/docs/proxy/virtual_keys)
- [LiteLLM agents](https://docs.litellm.ai/docs/agents)
- Live OpenAPI on the proxy: `GET {litellmHostUrl}/openapi.json` (title `LiteLLM API`, version 1.113.1)

## Integration-wide

- Base URL: customer-configured `litellmHostUrl`. The proxy root, with no `/v1` suffix. Self-hosted; there is no Port-side default host. Verified local value `http://localhost:4000`.
- App host: the proxy UI is `{litellmHostUrl}/ui`. There is no separate public app host.
- Auth: `Authorization: Bearer <token>`. The token is the proxy master key or a virtual key. Virtual keys are limited to the models, agents, and MCP servers granted to them. A missing token returns 401 `{"error":"no token provided"}` on protected routes. Source: virtual keys docs and `GET /v1/agents` without a token on 1.113.1.
- Pagination: `GET /v1/agents` and `GET /v1/mcp/server` return a JSON array and have no page parameters (OpenAPI 1.113.1). `GET /v1/skills` returns `ListSkillsResponse` (`data`, `has_more`, `next_page`) and accepts `limit`, `after_id`, `before_id`. On `custom_llm_provider=litellm_proxy`, `limit=2` set `has_more: true` with `next_page: null`, and repeating the request with `after_id` set to the last id returned the same page. `limit=100` returned all 11 skills with `has_more: false`. On 1.113.1 `next_page` is always null and `after_id` is ignored over HTTP, so a list route cannot be paged. The client makes one request per kind and reads only `has_more`: when it is true the sync fails instead of returning a partial list (which would delete the missing entities from Port), so the skill kind must request a `limit` that holds every skill. `next_page` is ignored.
- Rate limits: `UNKNOWN` for these admin list routes. Virtual keys have `rpm_limit` and `tpm_limit` for model calls, not for catalog reads. Ocean's HTTP retry handles 429. No integration limiter is configured.
- Webhooks: resync only. `UNKNOWN` whether the proxy emits a signed catalog webhook for agent, MCP server, or skill changes. Live events stay off.
- Error envelope: HTTP status plus a JSON body. 401 is an authentication failure. 403 means the key cannot use that resource. 401 raises `InvalidTokenError` and 403 raises `MissingScopeError`. Any other error status, including 404, fails the request. A body that is not JSON (for example the `/ui` HTML page) fails with the content type and endpoint. Do not log response bodies.

### Resources (sync kinds)

| Kind | List endpoint | Get-one endpoint | Parent | Notes |
|---|---|---|---|---|
| agent | `GET /v1/agents` | `GET /v1/agents/{agent_id}` | none | JSON array. Identifier `agent_id`. |
| mcp-server | `GET /v1/mcp/server` | `GET /v1/mcp/server/{server_id}` | none | JSON array. Identifier `server_id`. Do not sync `credentials`. |
| skill | `GET /v1/skills?custom_llm_provider=litellm_proxy` | `UNKNOWN` single-skill body route | none | Page object. Identifier `id`. The default `beta=true` route is Anthropic and fails without an Anthropic key. |

These kinds are documented here so the client matches the API. Exporters land in the kinds change, not the client scaffold.

### Permissions / scopes

| Kind / feature | Scope | Required? |
|---|---|---|
| startup readiness | none (`GET /health/readiness` is unauthenticated and accepts a wrong token) | yes, to confirm the host |
| startup token check | any valid master or virtual key (`GET /v1/models`) | yes, so a wrong token fails at startup |
| agent | proxy admin, or a virtual key allowed to read agents | yes |
| mcp-server | proxy admin, or a virtual key allowed to read MCP servers | yes |
| skill | proxy admin. `custom_llm_provider=litellm_proxy` also requires at least one model so the router exists | yes |

Source: virtual keys docs, plus 401/403 behavior on 1.113.1. LiteLLM does not use OAuth scopes for these routes. A 403 names the endpoint and points at the virtual-key docs.

### Data formats

- Timestamps: ISO 8601 strings on skills (`created_at`, `updated_at`). Agent timestamps were not required for the client.
- Agent `execution_mode`: `autonomous`, `delegated`, `both`.
- MCP `auth_type`: `none`, `api_key`, `bearer_token`, `basic`, `authorization`, `oauth2`, and other proxy auth types. Do not copy credential values into the catalog.
