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
- Pagination: `GET /v1/agents` and `GET /v1/mcp/server` return a JSON array and have no page parameters (OpenAPI 1.113.1). `GET /v1/skills` returns `ListSkillsResponse` (`data`, `has_more`, `next_page`) and accepts `limit`, `after_id`, `before_id`. `limit` defaults to 10 and `custom_llm_provider` defaults to `anthropic`. On `custom_llm_provider=litellm_proxy`, `limit=2` set `has_more: true` with `next_page: null`, and repeating the request with `after_id` set to the last id returned the same page. `limit=100` returned all 11 skills with `has_more: false`. The client follows `next_page` only when it is an http(s) URL on the configured host. `has_more` without a usable `next_page` fails the sync, so the short page is not treated as the full catalog and the missing skills are not deleted. `after_id` is not used.
- Rate limits: `UNKNOWN` for these admin list routes. Virtual keys have `rpm_limit` and `tpm_limit` for model calls, not for catalog reads. Ocean's HTTP retry handles 429. No integration limiter is configured.
- Webhooks: resync only. `UNKNOWN` whether the proxy emits a signed catalog webhook for agent, MCP server, or skill changes. Live events stay off.
- Error envelope: HTTP status plus a JSON body. 401 is an authentication failure. 403 means the key cannot use that resource. A 404 fails the request unless the caller passes `ignored_errors` for a missing get-one resource. Do not log response bodies.

### Resources (sync kinds)

| Kind | List endpoint | Get-one endpoint | Parent | Notes |
|---|---|---|---|---|
| agent | `GET /v1/agents` | `GET /v1/agents/{agent_id}` | none | JSON array. Identifier `agent_id`. `health_check` stays off so the proxy does not call each agent URL. |
| mcp-server | `GET /v1/mcp/server` | `GET /v1/mcp/server/{server_id}` | none | JSON array. Identifier `server_id`. |
| skill | `GET /v1/skills?custom_llm_provider=litellm_proxy` | `GET /v1/skills/{skill_id}?custom_llm_provider=litellm_proxy` | none | Page object. Identifier `id`. The default provider is Anthropic and fails without an Anthropic key. |

Exporters request those routes. A missing get-one resource is ignored with `ignored_errors` for HTTP 404. Before an agent or MCP server is yielded, these fields are removed at every level: `keys` (virtual-key tokens), `credentials`, `static_headers`, `env`, `env_vars`, `auth`, `headers`, `query_params`, `body`, `securitySchemes`, and `signatures`. MCP `url` and `source_url` also lose userinfo, secret query parameters, and secret-looking path segments. OpenAPI examples put either a server id or a name such as `github` in `object_permission.mcp_servers`. Agent export resolves alias and `server_name` to `server_id` and drops values that match neither, so Port does not create a stub MCP entity for an alias. Skills always pass `custom_llm_provider=litellm_proxy` and `limit` from the selector (default 100).

### Permissions / scopes

| Kind / feature | Scope | Required? |
|---|---|---|
| startup readiness | none (`GET /health/readiness` is unauthenticated) | yes, to confirm the host |
| agent | proxy admin, or a virtual key allowed to read agents | yes |
| mcp-server | proxy admin, or a virtual key allowed to read MCP servers | yes |
| skill | proxy admin. `custom_llm_provider=litellm_proxy` also requires at least one model so the router exists | yes |

Source: virtual keys docs, plus 401/403 behavior on 1.113.1. LiteLLM does not use OAuth scopes for these routes. A 403 names the endpoint and points at the virtual-key docs.

### Data formats

- Timestamps: ISO 8601 strings on skills (`created_at`, `updated_at`). Agent timestamps were not required for the client.
- Agent `execution_mode`: `autonomous`, `delegated`, `both`.
- MCP `auth_type`: `none`, `api_key`, `bearer_token`, `basic`, `authorization`, `oauth2`, and other proxy auth types. Do not copy credential values into the catalog.
