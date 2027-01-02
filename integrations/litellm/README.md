# LiteLLM

Sync a LiteLLM AI gateway proxy into Port.

The proxy base URL and bearer token are `litellmHostUrl` and `litellmAccessToken`. Startup calls `GET /health/readiness`. Agents, MCP servers, skills, memory entries, daily spend per model, daily usage per agent, and agent sessions are separate sync kinds.

Actions: `create_agent`, `update_agent` (changes an agent's name, URL, description, MCP servers, or other settings), `trigger_agent` (sends a message over A2A; with `reportCompletion` it waits and reports the reply, otherwise it returns the task without waiting), and `get_task` (checks a task's state and reply with A2A `tasks/get`). Each finishes in the same run; LiteLLM sends no webhooks.

API facts for this proxy are in `KNOWLEDGE.md`.

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/)

#### Develop & improve the integration - [Ocean integration development documentation](https://docs.port.io/context-lake/ingestion/ingest-data-into-port/custom-integration/custom-coded-ocean-integration/overview/)
