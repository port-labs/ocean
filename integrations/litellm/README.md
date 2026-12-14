# LiteLLM

Sync a LiteLLM AI gateway proxy into Port.

The proxy base URL and bearer token are `litellmHostUrl` and `litellmAccessToken`. Startup calls `GET /health/readiness`. Agents, MCP servers, skills, and memory entries are separate sync kinds.

Actions: `create_agent`, `trigger_agent` (sends a message over A2A and reports the reply), and `assign_mcp_servers`. Each finishes in the same run; LiteLLM sends no webhooks.

API facts for this proxy are in `KNOWLEDGE.md`.

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/)

#### Develop & improve the integration - [Ocean integration development documentation](https://docs.port.io/context-lake/ingestion/ingest-data-into-port/custom-integration/custom-coded-ocean-integration/overview/)
