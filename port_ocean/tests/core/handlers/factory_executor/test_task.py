from typing import Any

import pytest
from pydantic import ValidationError

from port_ocean.core.handlers.factory_executor.task import FactoryTaskEnvelope


def _task() -> dict[str, Any]:
    """A task as the factory builds it."""
    return {
        "stage_run": "run-1",
        "attempt": {"number": 2, "max": 3},
        "work_item": {"identifier": "wi-1", "title": "Fix it"},
        "line": "line-1",
        "stage": {
            "identifier": "build",
            "title": "Build",
            "instructions": "",
            "config": {"agentId": "a-1"},
        },
        "inputs": {"artifacts": {"plan": "x"}, "drafts": {}},
        "expected_output": {"type": "object"},
        "feedback": {
            "previous_reason": "tests failed",
            "answers": None,
            "guidance": None,
            "taken_over_by": None,
        },
        "session": {"continue": "session-1"},
        "report": {"url": "https://port/report", "heartbeat_seconds": 300},
        "prompt": "do it",
    }


def test_reads_the_task_the_factory_sends() -> None:
    # Act
    task = FactoryTaskEnvelope.model_validate(_task())

    # Assert
    assert task.session.continue_session == "session-1"
    assert task.stage.config == {"agentId": "a-1"}
    assert task.feedback.previous_reason == "tests failed"
    assert task.attempt.deadline is None


def test_ignores_fields_it_does_not_know() -> None:
    # Arrange
    task = _task()
    task["added_later"] = 1
    task["report"]["added_later"] = 1

    # Act / Assert
    assert FactoryTaskEnvelope.model_validate(task).stage_run == "run-1"


def test_rejects_a_task_without_a_report_url() -> None:
    # Arrange
    task = _task()
    del task["report"]["url"]

    # Act / Assert
    with pytest.raises(ValidationError, match="report.url"):
        FactoryTaskEnvelope.model_validate(task)
