from port_ocean.context.ocean import ocean

from cursor_cloud_agents.actions.cancel_agent import CancelAgentExecutor
from cursor_cloud_agents.actions.create_agent_executor import CreateAgentExecutor
from cursor_cloud_agents.actions.trigger_agent import TriggerAgentExecutor


def register_action_executors() -> None:
    """Register all action executors."""
    ocean.register_action_executor(CreateAgentExecutor())
    ocean.register_action_executor(TriggerAgentExecutor())
    ocean.register_action_executor(CancelAgentExecutor())
