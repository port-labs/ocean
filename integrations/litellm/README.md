# LiteLLM

Sync a LiteLLM AI gateway proxy into Port.

The proxy base URL and bearer token are `litellmHostUrl` and `litellmAccessToken`. Startup calls `GET /health/readiness`. Agents, MCP servers, skills, memory entries, daily spend per model, and daily usage per agent are separate sync kinds.

API facts for this proxy are in `KNOWLEDGE.md`.

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/)

#### Develop & improve the integration - [Ocean integration development documentation](https://docs.port.io/context-lake/ingestion/ingest-data-into-port/custom-integration/custom-coded-ocean-integration/overview/)
