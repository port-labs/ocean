from port_ocean.context.ocean import ocean

from gcp_core.actions.cancel_agent_task_executor import CancelAgentTaskExecutor
from gcp_core.actions.create_agent_session_executor import CreateAgentSessionExecutor
from gcp_core.actions.delete_agent_session_executor import DeleteAgentSessionExecutor
from gcp_core.actions.get_agent_task_executor import GetAgentTaskExecutor
from gcp_core.actions.read_agent_conversation_executor import (
    ReadAgentConversationExecutor,
)
from gcp_core.actions.send_agent_message_executor import SendAgentMessageExecutor


def register_action_executors() -> None:
    ocean.register_action_executor(SendAgentMessageExecutor())
    ocean.register_action_executor(GetAgentTaskExecutor())
    ocean.register_action_executor(CancelAgentTaskExecutor())
    ocean.register_action_executor(CreateAgentSessionExecutor())
    ocean.register_action_executor(DeleteAgentSessionExecutor())
    ocean.register_action_executor(ReadAgentConversationExecutor())
