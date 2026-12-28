"""The contract an integration publishes to run as a factory executor.

The factory runs every integration executor the same way, through the
integration's own actions, so the contract only names those actions and the few
things the factory cannot infer.

Action I/O convention:
    - start receives ``prompt``, and resume receives ``prompt`` and ``sessionId``, the
      session to continue. Both also receive each setting of the stage as its own
      input, and ``task``, a ``FactoryTaskEnvelope`` with the details behind the prompt.
      An action that does not need ``task`` can leave the input out.
    - start and resume should return ``sessionId``, the ``external_id`` of the session's
      ``_agent_session`` entity: the factory uses it to link the stage run to that
      entity. Without it the stage run has no link, and its session cannot be continued
      or cancelled.
    - cancel receives ``sessionId``.

A setting that holds a secret is declared with ``sensitive_field()``, in the settings and
in the inputs of the actions. The stage then names an organization secret, and Port sends
its value encrypted.

A stage can have an execution identity. The factory then runs every action with it, also
cancel, and Port rejects an identity that is not in ``ACTION_EXECUTION_IDENTITIES``.
"""

from typing import Any, Self

from pydantic import BaseModel, ConfigDict, model_validator

from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor

# What the factory sends itself, so a setting cannot have one of these names.
FACTORY_INPUTS = frozenset({"task", "prompt", "sessionId"})


def _require_input(executor: type[AbstractExecutor], name: str) -> None:
    if name not in executor.ACTION_INPUTS.json_properties():
        raise ValueError(f"Action '{executor.ACTION_NAME}' must have a '{name}' input")


def _reject_unsent_inputs(executor: type[AbstractExecutor], sent: set[str]) -> None:
    if unsent := sorted(executor.ACTION_INPUTS.json_required() - sent):
        raise ValueError(
            f"Action '{executor.ACTION_NAME}' requires {unsent}, which the factory does "
            "not always send, so they must be optional"
        )


class FactoryExecutor(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True, extra="forbid")

    title: str
    # Its ACTION_INPUTS must have a ``prompt`` field, and a field for each setting.
    start: type[AbstractExecutor]
    # Its ACTION_INPUTS must have ``prompt`` and ``sessionId`` fields.
    # None: ``start`` is called again, with the session, so it must have both, and
    # ``sessionId`` must be optional.
    resume: type[AbstractExecutor] | None = None
    # Its ACTION_INPUTS must have a ``sessionId`` field.
    # None: the factory cancels the workflow run only.
    cancel: type[AbstractExecutor] | None = None
    # What a user can set on a stage that uses this executor.
    settings: type[BaseModel] | None = None
    # Extra guidance appended to the agent's report instructions.
    instructions: str | None = None

    @model_validator(mode="after")
    def _validate_actions_read_what_the_factory_sends(self) -> Self:
        _require_input(self.start, "prompt")
        resume = self.resume or self.start
        _require_input(resume, "prompt")
        _require_input(resume, "sessionId")
        if self.cancel:
            _require_input(self.cancel, "sessionId")
        return self

    @model_validator(mode="after")
    def _validate_settings(self) -> Self:
        settings_schema = self.settings.model_json_schema() if self.settings else None
        settings = settings_schema.get("properties", {}) if settings_schema else {}
        if reserved := sorted(FACTORY_INPUTS & settings.keys()):
            raise ValueError(f"Settings {reserved} have the name of a factory input")
        for name in settings:
            _require_input(self.start, name)
        for executor in {self.start, self.resume or self.start}:
            inputs = executor.ACTION_INPUTS.json_properties()
            for name in settings.keys() & inputs.keys():
                if settings[name].get("sensitive") is True and (
                    inputs[name].get("sensitive") is not True
                ):
                    raise ValueError(
                        f"The '{name}' input of action '{executor.ACTION_NAME}' must be "
                        "sensitive, like the setting"
                    )
        return self

    @model_validator(mode="after")
    def _validate_required_inputs_are_always_sent(self) -> Self:
        sent = {"task", "prompt"}
        if self.settings:
            sent |= set(self.settings.model_json_schema().get("required", []))
        _reject_unsent_inputs(self.start, sent)
        if self.resume and self.resume is not self.start:
            _reject_unsent_inputs(self.resume, sent | {"sessionId"})
        if self.cancel:
            _reject_unsent_inputs(self.cancel, {"sessionId"})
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
