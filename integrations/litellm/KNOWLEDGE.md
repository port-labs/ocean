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
- Pagination: `GET /v1/agents` and `GET /v1/mcp/server` return a JSON array and have no page parameters (OpenAPI 1.113.1). `GET /v1/skills` returns `ListSkillsResponse` (`data`, `has_more`, `next_page`) and accepts `limit`, `after_id`, `before_id`. `limit` defaults to 10, has no maximum in the OpenAPI, and `custom_llm_provider` defaults to `anthropic`. On `custom_llm_provider=litellm_proxy` the proxy (source: `litellm/llms/litellm_proxy/skills/transformation.py`, 1.113.1) reads skills with a database `take=limit`, always sends `next_page: null`, and sets `has_more` to `len(data) >= limit`. So `has_more` is also true when exactly `limit` skills exist. `after_id` and `offset` are not applied on this route: both return the first page again. `limit=500` returned all 11 skills with `has_more: false`. Since these routes cannot be paged, the client makes one request per kind and reads only `has_more`; `next_page` is ignored. When `has_more` is true the sync fails instead of returning a partial list, which would delete the missing entities from Port. The skill kind therefore requests one page with `pageSize` (default 1000) and the error tells the user to raise it.
- Rate limits: `UNKNOWN` for these admin list routes. Virtual keys have `rpm_limit` and `tpm_limit` for model calls, not for catalog reads. Ocean's HTTP retry handles 429. No integration limiter is configured.
- Webhooks: resync only. `UNKNOWN` whether the proxy emits a signed catalog webhook for agent, MCP server, or skill changes. Live events stay off.
- Error envelope: HTTP status plus a JSON body. 401 is an authentication failure. 403 means the key cannot use that resource. 401 raises `InvalidTokenError` and 403 raises `MissingScopeError`. Any other error status, including 404, fails the request. A body that is not JSON (for example the `/ui` HTML page) fails with the content type and endpoint. Do not log response bodies.

### Resources (sync kinds)

| Kind | List endpoint | Parent | Notes |
|---|---|---|---|
| mcp-server | `GET /v1/mcp/server` | none | JSON array. Identifier `server_id`. `status` is the last health check (`healthy`, `reachable`, `unhealthy`, `unknown`). |
| skill | `GET /v1/skills?custom_llm_provider=litellm_proxy` | none | Page object. Identifier `id`. The default provider is Anthropic and fails without an Anthropic key. |
| agent | `GET /v1/agents` | skills, MCP servers | JSON array. Identifier `agent_id`. `health_check` stays off so the proxy does not call each agent URL. |
| memory | `GET /v1/memory?page=&page_size=500` | none | `{memories, total}`, offset paging ordered by `updated_at desc`, `page_size` max 500. Identifier `memory_id`; `key` is not unique because each user or team can hold its own entry. No agent, skill, or MCP link exists, so the kind has no relations. |

Kinds sync in that order so agent relations resolve. There is no environment kind: the proxy has no environment routes, only a free-text `litellm_params.environment` label on agents (on the verified proxy `production`, `retired`, or unset), which is mapped to the agent's `environment` property. Resync only lists; there is no get-one call because live events are off.

Every record is reduced to an allowlist of fields per kind (`litellm/helpers/redaction.py`) before Ocean sees it, because Ocean sends raw records to Port as mapping examples. Fields the proxy adds in a later version are dropped until they are listed. Left out: agent `keys`, `static_headers`, `extra_headers`, `kill_switch`, `identity`, and the card's `securitySchemes`, `security`, and `signatures`; MCP `credentials`, headers, `env`, `env_vars`, `command`, `args`, OAuth and token-exchange settings, and `health_check_error`; `object_permission.verification_tokens`. Free-form objects (agent `litellm_params`, memory `metadata`) are kept minus keys that name a credential (`api_key`, `*_token`, `*_secret`, `password`, and similar); the proxy also replaces provider credentials in `litellm_params` before answering. Every URL field (MCP `url` and `source_url`, the agent card `url`, `documentationUrl`, `iconUrl`, provider and interface URLs) loses userinfo, secret query parameters, and secret-looking path segments.

Bad records: a page that is not a JSON array or a `data`/`has_more`/`next_page` object fails the sync. Inside a valid page, a record without its identifier (`agent_id`, `server_id`, `id`) is skipped with a warning naming the endpoint, because it cannot become an entity; the record is not logged since it can hold secrets. Other fields are not type-checked: the mapping reads the raw item, and Port rejects a property of the wrong type for that entity only, which also makes Ocean skip the delete phase. So a proxy upgrade that changes a field type does not delete entities.

Relations:

- Agent to skill uses `litellm_params.skill_ids` only. The proxy stores any string there, so agent export lists skills first and drops ids that match no skill, so Port does not create an empty skill entity. If the skills cannot be listed (403, no model on the proxy, or more than 10000 skills), agents get no skill relations and a warning is logged. `agent_card_params.skills[].id` is the A2A card's capability id: on the verified proxy most match a LiteLLM skill id, but one agent declares `chat`, which is not a skill. Mapping it would create a stub skill entity.
- Agent to MCP server uses `object_permission.mcp_servers`. OpenAPI examples put either a server id or a name such as `github` there. The proxy resolves such a reference by `server_id`, then `alias`, then `server_name` (`resolve_mcp_server` and `get_mcp_server_by_name` on 1.113.1), and `mcp_servers` is typed `list[str]`. Agent export lists MCP servers first and applies the same priority to turn every reference into a `server_id`, dropping values that match nothing, so Port does not create a stub MCP entity for a name. If the key cannot list MCP servers (403), agents get no MCP relations and a warning is logged, because unchecked references would create empty MCP entities; any other failure stops the sync.

Memory: `value` is free-text context that agents and users store, so the exporter drops it unless the selector's `includeValue` is on. Because an entry written during the sync can move between offset pages, the exporter counts distinct `memory_id`s against `total` and fails the sync if any are missing, so Port does not delete an entry it skipped. A full page that adds no new ids also fails, in case a proxy ignores `page`.

Skills always pass `custom_llm_provider=litellm_proxy` and `limit` from the selector `pageSize` (default 1000, max 10000).

Skill content is not synced because no authenticated route returns it on 1.113.1. `LiteLLM_SkillsTable` stores `instructions` (the SKILL.md text) and `file_content` (the uploaded zip), but `GET /v1/skills` and `GET /v1/skills/{skill_id}` build the response with `db_skill_to_response`, which returns only `id`, `display_title`, `description`, `source`, `type`, `latest_version`, `created_at`, and `updated_at`. `GET /v1/skills/{skill_id}/archive` serves the zip with SKILL.md, but it is unauthenticated and returns 404 unless `litellm_settings.public_skills_index: true`, which publishes every stored skill to anyone who can reach the proxy; the integration does not depend on it. The `/skill-hub/skills` catalog is a separate store with its own records: on the verified proxy 10 of the 11 skills also appear there under a slug name (`Incident triage` is `incident-triage`) with a different id, and agents reference only the `/v1/skills` ids. Hub entries do not hold content either: the one tested had `content_url` and `download_url` null, no versions, a `source` URL pointing at an external zip, and both `/content` and `/archive` returned 404 ("no longer refers to a managed archive").

### Permissions / scopes

| Kind / feature | Scope | Required? |
|---|---|---|
| startup readiness | none (`GET /health/readiness` is unauthenticated and accepts a wrong token) | yes, to confirm the host |
| startup token check | any valid master or virtual key (`GET /v1/models`) | yes, so a wrong token fails at startup |
| agent | proxy admin, or a virtual key allowed to read agents | yes |
| mcp-server | proxy admin, or a virtual key allowed to read MCP servers | yes |
| skill | proxy admin. `custom_llm_provider=litellm_proxy` also requires at least one model so the router exists | yes |
| memory | proxy admin sees every entry; a virtual key sees only entries scoped to its `user_id` or `team_id`, and a key with neither sees none | yes |

Source: virtual keys docs, plus 401/403 behavior on 1.113.1. LiteLLM does not use OAuth scopes for these routes. A 403 names the endpoint and points at the virtual-key docs.

### Actions

Each action finishes inside `execute` and reports its own result: LiteLLM sends no webhooks, so `WEBHOOK_PROCESSOR_CLASS` is `None` and live events stay off. Verified with the master key on 1.113.1; not verified with a virtual key. Ocean does not retry POST or PATCH, so a failed create or message is never sent twice.

| Action | Route | Notes |
|---|---|---|
| `create_agent` | `POST /v1/agents` | Only `agent_name` is required. Given `agent_card_params` `name`, `url`, and `description`, the proxy fills in the rest of the card (version, protocol, input modes, a default `chat` skill). A duplicate name returns 400 `Agent with name ... already exists`. `config` accepts only `litellm_params`, `agent_card_params`, `execution_mode`, `enabled`, and the rate limits. The action runs with the integration's key, often the master key, so fields that grant access or carry credentials (`object_permission`, `access_group_ids`, `static_headers`, `extra_headers`, `identity`, `kill_switch`) are rejected; MCP servers go through the `mcpServers` input, which checks each one. |
| `trigger_agent` | `POST /a2a/{agent_id}` | JSON-RPC `message/send`, and `tasks/get` for a task that is still running. This is the agent card's `url`; the proxy picks the call from the JSON-RPC `method`, and `/v1/a2a/{agent_id}/message/send` behaves the same. The proxy forwards it to the card `url` and returns the agent server's answer. `reportCompletion` (default false, like the Claude managed agents and Cursor integrations) decides whether the run waits: when false, `message/send` carries `configuration.blocking: false`, which the proxy passes through unchanged in `MessageSendParams`, so an agent server that honors it answers with the Task as soon as it accepts the message, and the run completes with that Task's `taskId` and state without calling `tasks/get`. `blocking` is a hint: a server that ignores it answers in full, and that answer is reported. When true, no `configuration` is sent and the proxy's A2A client forwards `blocking: true` (seen at the agent server on 1.113.1), so the run ends with the reply. The result is a Message (a finished turn) or a Task with `status.state`. LiteLLM has no session resource: `contextId` is the A2A conversation id, and sending it back continues the conversation if the agent server supports that. A Task in `input-required` or `auth-required` ends the run with the `Input required` label; sending the reply's `contextId` and `taskId` back answers that task instead of starting a new one. An unknown agent returns HTTP 404 with a JSON-RPC error; an agent server's own JSON-RPC error comes back with HTTP 200. The run waits `timeoutSeconds` (default 600, at most 6000, which is the proxy's own `DEFAULT_A2A_AGENT_TIMEOUT` for agent servers), sent as the timeout of that request instead of `OCEAN__CLIENT_TIMEOUT`. With `reportCompletion`, if the agent answers with a Task that is still `submitted` or `working`, the run checks it with `tasks/get` every 10 seconds until it ends, needs input, or the time runs out. The proxy forwards `tasks/get` to the agent server as is, so an agent server that does not implement it ends the run with the `Task running` label. Ocean acknowledges a run before executing it, so a long wait does not hand the run to another worker; a shutdown during the wait stops it. |
| `get_task` | `POST /a2a/{agent_id}` | JSON-RPC `tasks/get` with `{"id": taskId}`, forwarded to the agent server as is. It is how a workflow comes back to a task `trigger_agent` started without waiting; A2A push notifications (`tasks/pushNotificationConfig/set`) would avoid polling, but they need the agent server to support them and the proxy only accepts HTTPS callback URLs, so they are not used. The run is reported the same way as `trigger_agent`: a failed task fails the run, a completed one reports the reply, and one still `submitted` or `working` succeeds with the `Task running` label and its state in the output, so a workflow can check again. An unknown task is the agent server's JSON-RPC error (A2A `TaskNotFoundError`, -32001), which fails the run. The request waits at most 60 seconds, since it only reads the task. |
| `assign_mcp_servers` | `GET` then `PATCH /v1/agents/{agent_id}` | PATCH merges `object_permission` field by field, but `mcp_servers` itself is replaced as a whole list, so the action sends the current list plus the new servers. The proxy stores any string in `mcp_servers`, including one that matches no server, so each requested server is checked against `/v1/mcp/server` first. Runs for one agent are partitioned by `agentId` so two runs cannot overwrite each other. |

Not offered because 1.113.1 has no route for them:

- Assign a skill: no LiteLLM code reads `litellm_params.skill_ids` or links an agent to a `/v1/skills` record. `agent_card_params.skills` is descriptive A2A card metadata, and `object_permission` drops a `skills` field.
- Pause or terminate a session: there is no session resource. `tasks/cancel` is forwarded to the agent server as is (the test runtime answers `Method not found`), `POST /v1/agents/{agent_id}/kill_switch` only calls a webhook an admin configured beforehand, and `enabled: false` does not stop the A2A route from accepting messages.

### Data formats

- Timestamps: ISO 8601 strings on skills (`created_at`, `updated_at`). Agent timestamps were not required for the client.
- Agent `execution_mode`: `autonomous`, `delegated`, `both`.
- MCP `auth_type`: `none`, `api_key`, `bearer_token`, `basic`, `authorization`, `oauth2`, and other proxy auth types. Do not copy credential values into the catalog.
