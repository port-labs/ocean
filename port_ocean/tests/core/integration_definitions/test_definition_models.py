import json
from pathlib import Path

import pytest
from pydantic.v1 import ValidationError

from port_ocean.core.handlers.factory_executor.handler import FactoryExecutorHandler
from port_ocean.core.handlers.factory_executor.models import FactoryExecutor
from port_ocean.core.handlers.integration_actions.models import (
    IntegrationActionsDocument,
)

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _executor(**overrides: object) -> dict[str, object]:
    return {"kind": "claude_managed_agent", "answer": "structured", **overrides}


def test_factory_executor_roundtrips_with_aliases() -> None:
    # Arrange
    raw = _executor(
        endedWithoutReport="Agent ended without a report",
        sessionUrlKeys=["session_url"],
        behavior={
            "validate": [
                {"type": "execution_identity_service_account"},
                {
                    "type": "installation_resolve",
                    "gateway": "claude",
                    "integrationTitle": "Claude",
                },
            ],
            "continueSession": {"sessionProperties": ["session_id"]},
        },
    )

    # Act
    definition = FactoryExecutor.parse_obj(raw).to_definition()

    # Assert
    assert definition["endedWithoutReport"] == "Agent ended without a report"
    assert definition["behavior"]["continueSession"]["sessionProperties"] == [
        "session_id"
    ]
    assert [rule["type"] for rule in definition["behavior"]["validate"]] == [
        "execution_identity_service_account",
        "installation_resolve",
    ]
    assert FactoryExecutor.parse_obj(definition).to_definition() == definition


def test_factory_executor_rejects_unknown_rule_type() -> None:
    # Act / Assert
    with pytest.raises(ValidationError):
        FactoryExecutor.parse_obj(_executor(behavior={"validate": [{"type": "nope"}]}))


def test_factory_executor_rejects_unknown_answer_mode() -> None:
    # Act / Assert
    with pytest.raises(ValidationError):
        FactoryExecutor.parse_obj(_executor(answer="loud"))


def test_handler_publishes_nothing_without_contract_class() -> None:
    # Act / Assert
    assert FactoryExecutorHandler.contract() is None


def test_handler_builds_contract_from_contract_class() -> None:
    # Arrange
    class Contract(FactoryExecutor):
        kind: str = "demo"
        answer: str = "plain"  # type: ignore[assignment]

    class Handler(FactoryExecutorHandler):
        CONTRACT_CLASS = Contract

    # Act
    contract = Handler.contract()

    # Assert
    assert contract is not None
    assert contract.kind == "demo"


def test_actions_document_rejects_duplicate_action_names() -> None:
    # Arrange
    action = {"name": "a", "icon": "x", "description": "d"}

    # Act / Assert
    with pytest.raises(ValidationError, match="duplicate action names"):
        IntegrationActionsDocument.parse_obj({"actions": [action, action]})


def test_actions_document_rejects_duplicate_input_names() -> None:
    # Arrange
    item = {"name": "i", "title": "I", "type": "string"}
    action = {"name": "a", "icon": "x", "description": "d", "inputs": [item, item]}

    # Act / Assert
    with pytest.raises(ValidationError, match="duplicate input names"):
        IntegrationActionsDocument.parse_obj({"actions": [action]})


def test_actions_document_accepts_every_existing_integration_spec() -> None:
    # Arrange
    specs = sorted((_REPO_ROOT / "integrations").glob("*/.port/spec.json"))
    assert specs

    for spec_path in specs:
        spec = json.loads(spec_path.read_text())
        if "actions" not in spec:
            continue

        # Act
        document = IntegrationActionsDocument.parse_obj(
            {
                "actionsProcessingEnabled": spec.get("actionsProcessingEnabled", True),
                "actions": spec["actions"],
            }
        )

        # Assert
        assert len(document.to_definition()["actions"]) == len(
            spec["actions"]
        ), spec_path
