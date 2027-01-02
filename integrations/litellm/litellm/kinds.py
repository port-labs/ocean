from enum import StrEnum


class ObjectKind(StrEnum):
    AGENT = "agent"
    MCP_SERVER = "mcp-server"
    SKILL = "skill"
    MEMORY = "memory"
    MODEL_COST = "model-cost"
    AGENT_USAGE = "agent-usage"
    SESSION = "session"
