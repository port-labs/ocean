from port_ocean.context.ocean import ocean

from gcp_core.actions.cancel_agent_task_executor import CancelAgentTaskExecutor
from gcp_core.actions.delete_agent_session_executor import DeleteAgentSessionExecutor
from gcp_core.actions.get_agent_task_executor import GetAgentTaskExecutor
from gcp_core.actions.trigger_agent_executor import TriggerAgentExecutor


def register_action_executors() -> None:
    ocean.register_action_executor(TriggerAgentExecutor())
    ocean.register_action_executor(GetAgentTaskExecutor())
    ocean.register_action_executor(CancelAgentTaskExecutor())
    ocean.register_action_executor(DeleteAgentSessionExecutor())
