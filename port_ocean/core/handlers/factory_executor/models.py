"""The contract an integration publishes to run as a factory executor.

The factory runs every integration executor the same way, through the
integration's own actions, so the contract only names those actions and the few
things the factory cannot infer.

Action I/O convention:
    - start / resume receive ``task``, a ``FactoryTaskEnvelope``. The stage settings
      are in ``task.stage.config``, and the session to continue in
      ``task.session``. They should return ``sessionId``, the ``external_id`` of
      the session's ``_agent_session`` entity: the factory uses it to link the stage
      run to that entity. Without it the stage run has no link, and its session
      cannot be continued or cancelled.
    - cancel receives ``sessionId``.
    - Each action also receives its own ``pinned_inputs``, next to these.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor


class FactoryAction(BaseModel):
    """An action the factory runs, and the inputs it always runs it with."""

    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True, extra="forbid")

    executor: type[AbstractExecutor]
    # Values for some of the executor's ACTION_INPUTS, when the factory needs another
    # value than the default other callers get.
    pinned_inputs: dict[str, Any] = Field(default_factory=dict)


class FactoryExecutor(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True, extra="forbid")

    title: str
    # Its ACTION_INPUTS must have a ``task: FactoryTaskEnvelope`` field.
    start: FactoryAction
    # Same input as ``start``. None: ``start`` is called again, with the session.
    resume: FactoryAction | None = None
    # Its ACTION_INPUTS must have a ``sessionId`` field.
    # None: the factory cancels the workflow run only.
    cancel: FactoryAction | None = None
    # What a user can set on a stage that uses this executor.
    settings: type[BaseModel] | None = None
    # Extra guidance appended to the agent's report instructions.
    instructions: str | None = None

    @field_validator("start", "resume", "cancel")
    @classmethod
    def _validate_required_input(
        cls, action: FactoryAction | None, info: ValidationInfo
    ) -> FactoryAction | None:
        required = "sessionId" if info.field_name == "cancel" else "task"
        if action and required not in action.executor.ACTION_INPUTS.model_fields:
            raise ValueError(
                f"Action '{action.executor.ACTION_NAME}' must have a '{required}' input"
            )
        return action

    @property
    def executors(self) -> list[type[AbstractExecutor]]:
        return [
            action.executor
            for action in (self.start, self.resume, self.cancel)
            if action is not None
        ]

    def settings_schema(self) -> dict[str, Any]:
        if self.settings is None:
            return {"type": "object", "properties": {}}
        return self.settings.model_json_schema()
