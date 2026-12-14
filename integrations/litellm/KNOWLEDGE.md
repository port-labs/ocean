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
- Pagination: `GET /v1/agents` and `GET /v1/mcp/server` return a JSON array and have no page parameters (OpenAPI 1.113.1). `GET /v1/skills` returns `ListSkillsResponse` (`data`, `has_more`, `next_page`) and accepts `limit`, `after_id`, `before_id`. `limit` defaults to 10, has no maximum in the OpenAPI, and `custom_llm_provider` defaults to `anthropic`. On `custom_llm_provider=litellm_proxy` the proxy (source: `litellm/llms/litellm_proxy/skills/transformation.py`, 1.113.1) reads skills with a database `take=limit`, always sends `next_page: null`, and sets `has_more` to `len(data) >= limit`. So `has_more` is also true when exactly `limit` skills exist. `after_id` and `offset` are not applied on this route: both return the first page again. `limit=500` returned all 11 skills with `has_more: false`. The client continues while `has_more` is true by following `next_page`; when there is no new `next_page` the sync fails instead of returning a partial list. The skill kind therefore requests one page with `pageSize` (default 1000) and the error tells the user to raise it. A `next_page` that is not on the configured host is refused.
- Rate limits: `UNKNOWN` for these admin list routes. Virtual keys have `rpm_limit` and `tpm_limit` for model calls, not for catalog reads. Ocean's HTTP retry handles 429. No integration limiter is configured.
- Webhooks: resync only. `UNKNOWN` whether the proxy emits a signed catalog webhook for agent, MCP server, or skill changes. Live events stay off.
- Error envelope: HTTP status plus a JSON body. 401 is an authentication failure. 403 means the key cannot use that resource. 401 raises `InvalidTokenError` and 403 raises `MissingScopeError`. Any other error status, including 404, fails the request. A body that is not JSON (for example the `/ui` HTML page) fails with the content type and endpoint. Do not log response bodies.

### Resources (sync kinds)

| Kind | List endpoint | Parent | Notes |
|---|---|---|---|
| mcp-server | `GET /v1/mcp/server` | none | JSON array. Identifier `server_id`. `status` is the last health check (`healthy`, `reachable`, `unhealthy`, `unknown`). |
| skill | `GET /v1/skills?custom_llm_provider=litellm_proxy` | none | Page object. Identifier `id`. The default provider is Anthropic and fails without an Anthropic key. |
| agent | `GET /v1/agents` | skills, MCP servers | JSON array. Identifier `agent_id`. `health_check` stays off so the proxy does not call each agent URL. |

Kinds sync in that order so agent relations resolve. Resync only lists; there is no get-one call because live events are off.

Before an agent or MCP server is yielded, these fields are removed at every level: `keys` (virtual-key tokens), `credentials`, `static_headers`, `env`, `env_vars`, `auth`, `headers`, `query_params`, `body`, `args` (MCP stdio command line), `securitySchemes`, `signatures`, and `verification_tokens`. MCP `url` and `source_url` also lose userinfo, secret query parameters, and secret-looking path segments.

Relations:

- Agent to skill uses `litellm_params.skill_ids` only. `agent_card_params.skills[].id` is the A2A card's capability id: on the verified proxy most match a LiteLLM skill id, but one agent declares `chat`, which is not a skill. Mapping it would create a stub skill entity.
- Agent to MCP server uses `object_permission.mcp_servers`. OpenAPI examples put either a server id or a name such as `github` there. Agent export lists MCP servers first and resolves alias and `server_name` to `server_id`, dropping values that match neither, so Port does not create a stub MCP entity for an alias. If the key cannot list MCP servers (403), agents keep the references as sent and a warning is logged; any other failure stops the sync.

Skills always pass `custom_llm_provider=litellm_proxy` and `limit` from the selector `pageSize` (default 1000, max 10000).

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
