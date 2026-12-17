import json
from pathlib import Path
from unittest.mock import patch

from port_ocean.core.handlers.actions.action_input import AbstractActionInput

from litellm.actions.registry import register_action_executors

SPEC = Path(__file__).parents[3] / ".port" / "spec.json"


def test_every_spec_action_has_one_executor_and_back() -> None:
    with patch("litellm.actions.registry.ocean") as ocean:
        register_action_executors()

    executors = [call.args[0] for call in ocean.register_action_executor.call_args_list]
    spec = json.loads(SPEC.read_text())
    assert spec["actionsProcessingEnabled"] is True
    assert sorted(executor.ACTION_NAME for executor in executors) == sorted(
        action["name"] for action in spec["actions"]
    )
    for executor in executors:
        assert executor.WEBHOOK_PROCESSOR_CLASS is None


def test_executor_inputs_match_spec_inputs() -> None:
    from litellm.actions.assign_mcp_servers_executor import AssignMcpServersInputs
    from litellm.actions.create_agent_executor import CreateAgentInputs
    from litellm.actions.get_task_executor import GetTaskInputs
    from litellm.actions.trigger_agent_executor import TriggerAgentInputs

    models: dict[str, type[AbstractActionInput]] = {
        "create_agent": CreateAgentInputs,
        "trigger_agent": TriggerAgentInputs,
        "get_task": GetTaskInputs,
        "assign_mcp_servers": AssignMcpServersInputs,
    }
    for action in json.loads(SPEC.read_text())["actions"]:
        model = models[action["name"]]
        assert {field["name"] for field in action["inputs"]} == set(model.model_fields)
        required = {
            field["name"] for field in action["inputs"] if field.get("required")
        }
        assert required == {
            name for name, field in model.model_fields.items() if field.is_required()
        }
