from port_ocean.context.ocean import ocean

from litellm.actions.create_agent_executor import CreateAgentExecutor
from litellm.actions.get_task_executor import GetTaskExecutor
from litellm.actions.trigger_agent_executor import TriggerAgentExecutor
from litellm.actions.update_agent_executor import UpdateAgentExecutor


def register_action_executors() -> None:
    """Register all action executors."""
    ocean.register_action_executor(CreateAgentExecutor())
    ocean.register_action_executor(UpdateAgentExecutor())
    ocean.register_action_executor(TriggerAgentExecutor())
    ocean.register_action_executor(GetTaskExecutor())
