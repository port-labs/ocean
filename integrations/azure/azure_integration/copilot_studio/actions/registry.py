from port_ocean.context.ocean import ocean

from azure_integration.copilot_studio.actions.trigger_agent_executor import (
    TriggerCopilotAgentExecutor,
)


def register_action_executors() -> None:
    ocean.register_action_executor(TriggerCopilotAgentExecutor())
