from cursor_cloud_agents.actions.abstract_executor import AbstractCursorExecutor
from cursor_cloud_agents.actions.create_agent.context import CreateAgentContext
from cursor_cloud_agents.actions.create_agent.handlers import CreateAgentHandler
from cursor_cloud_agents.actions.create_agent.v1_launch import (
    AGENT_CREATED_STATUS_LABEL,
    CREATE_FAILED_STATUS_LABEL,
    CREATING_STATUS_LABEL,
    launch_v1_agent,
)

__all__ = [
    "AGENT_CREATED_STATUS_LABEL",
    "CREATE_FAILED_STATUS_LABEL",
    "CREATING_STATUS_LABEL",
    "CreateAgentV1Handler",
    "launch_v1_agent",
]


class CreateAgentV1Handler(CreateAgentHandler):
    async def execute(
        self, executor: AbstractCursorExecutor, ctx: CreateAgentContext
    ) -> None:
        await launch_v1_agent(executor, ctx)
