"""The contract an integration publishes to run as a factory executor.

The factory runs every integration executor the same way, through the
integration's own actions, so the contract only names those actions and the few
things the factory cannot infer.

Action I/O convention:
    - start / resume receive ``task``, a ``FactoryTaskEnvelope``, with the session to
      continue in ``task.session``. They should return ``sessionId``, the
      ``external_id`` of the session's ``_agent_session`` entity: the factory uses it
      to link the stage run to that entity. Without it the stage run has no link, and
      its session cannot be continued or cancelled.
    - cancel receives ``sessionId``.
    - Every action also receives ``settings``, all the settings of the stage as one
      object. An action that does not need them can leave the input out.

A stage can have an execution identity. The factory then runs every action with it, also
cancel, and Port rejects an identity that is not in ``ACTION_EXECUTION_IDENTITIES``.
"""

from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationInfo,
    field_validator,
    model_validator,
)

from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor


def _require_input(executor: type[AbstractExecutor], name: str) -> None:
    if name not in executor.ACTION_INPUTS.model_fields:
        raise ValueError(f"Action '{executor.ACTION_NAME}' must have a '{name}' input")


class FactoryExecutor(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True, extra="forbid")

    title: str
    # Its ACTION_INPUTS must have a ``task: FactoryTaskEnvelope`` field, and a
    # ``settings`` field when the executor has settings.
    start: type[AbstractExecutor]
    # Same input as ``start``. None: ``start`` is called again, with the session.
    resume: type[AbstractExecutor] | None = None
    # Its ACTION_INPUTS must have a ``sessionId`` field.
    # None: the factory cancels the workflow run only.
    cancel: type[AbstractExecutor] | None = None
    # What a user can set on a stage that uses this executor.
    settings: type[BaseModel] | None = None
    # Extra guidance appended to the agent's report instructions.
    instructions: str | None = None

    @field_validator("start", "resume", "cancel")
    @classmethod
    def _validate_required_input(
        cls, executor: type[AbstractExecutor] | None, info: ValidationInfo
    ) -> type[AbstractExecutor] | None:
        if executor:
            _require_input(
                executor, "sessionId" if info.field_name == "cancel" else "task"
            )
        return executor

    @model_validator(mode="after")
    def _validate_settings_are_read(self) -> Self:
        if self.settings:
            _require_input(self.start, "settings")
        return self

    @property
    def executors(self) -> list[type[AbstractExecutor]]:
        return [
            executor
            for executor in (self.start, self.resume, self.cancel)
            if executor is not None
        ]

    def settings_schema(self) -> dict[str, Any]:
        if self.settings is None:
            return {"type": "object", "properties": {}}
        return self.settings.model_json_schema()
