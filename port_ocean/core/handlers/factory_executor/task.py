"""The task the factory hands to an executor's start and resume actions.

Unknown fields are ignored, so Port can add fields without breaking executors
that already run.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _TaskModel(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class TaskAttempt(_TaskModel):
    number: int
    max: int
    deadline: str | None = None


class TaskWorkItem(_TaskModel):
    identifier: str
    title: str
    description: str | None = None
    source_url: str | None = None
    requested_by: str | None = None


class TaskStage(_TaskModel):
    identifier: str
    title: str
    instructions: str
    # The stage settings.
    config: dict[str, Any] = Field(default_factory=dict)


class TaskInputs(_TaskModel):
    artifacts: dict[str, Any] = Field(default_factory=dict)
    drafts: dict[str, Any] = Field(default_factory=dict)


class TaskFeedback(_TaskModel):
    previous_reason: str | None = None
    answers: Any = None
    guidance: str | None = None
    taken_over_by: str | None = None


class TaskSession(_TaskModel):
    # The session to continue, or None to start a new one.
    continue_session: str | None = Field(default=None, alias="continue")


class TaskReport(_TaskModel):
    url: str
    heartbeat_seconds: int | None = None


class FactoryTaskEnvelope(_TaskModel):
    stage_run: str
    attempt: TaskAttempt
    work_item: TaskWorkItem
    line: str
    stage: TaskStage
    inputs: TaskInputs
    # JSON schema of the artifacts the stage has to report.
    expected_output: dict[str, Any] = Field(default_factory=dict)
    feedback: TaskFeedback = Field(default_factory=TaskFeedback)
    session: TaskSession = Field(default_factory=TaskSession)
    report: TaskReport
    prompt: str | None = None
