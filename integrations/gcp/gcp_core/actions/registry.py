from port_ocean.context.ocean import ocean

from gcp_core.actions.send_agent_message_executor import SendAgentMessageExecutor


def register_action_executors() -> None:
    ocean.register_action_executor(SendAgentMessageExecutor())
