import json
from typing import Any, ClassVar

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from pydantic import Field, model_validator


class PlainActionPayload(AbstractActionInput):
    """Base for Plain action inputs, validated from a run's execution properties."""


def _parse_object(value: Any) -> Any:
    """Port can deliver object inputs either as a dict or a JSON string."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError as error:
            raise ValueError("must be a JSON object") from error
    return value


class CreateThreadPayload(PlainActionPayload):
    customerId: str | None = None
    customerEmail: str | None = None
    customerExternalId: str | None = None
    title: str | None = None
    description: str | None = None
    # Plain priorities: 0 urgent, 1 high, 2 normal, 3 low.
    priority: int | None = Field(default=None, ge=0, le=3)
    labelTypeIds: list[str] | None = None
    assigneeUserId: str | None = None
    assigneeMachineUserId: str | None = None
    externalId: str | None = None
    threadFields: dict[str, Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def _parse(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("threadFields") is not None:
            return {**data, "threadFields": _parse_object(data["threadFields"])}
        return data

    @model_validator(mode="after")
    def _check(self) -> "CreateThreadPayload":
        identifiers = [
            self.customerId,
            self.customerEmail,
            self.customerExternalId,
        ]
        if sum(1 for value in identifiers if value) != 1:
            raise ValueError(
                "provide exactly one of customerId, customerEmail, customerExternalId"
            )
        if self.assigneeUserId and self.assigneeMachineUserId:
            raise ValueError(
                "provide only one of assigneeUserId and assigneeMachineUserId"
            )
        return self

    def customer_identifier(self) -> dict[str, str]:
        if self.customerId:
            return {"customerId": self.customerId}
        if self.customerEmail:
            return {"emailAddress": self.customerEmail}
        return {"externalId": str(self.customerExternalId)}

    def to_input(self) -> dict[str, Any]:
        data: dict[str, Any] = {"customerIdentifier": self.customer_identifier()}
        for source, target in (
            ("title", "title"),
            ("description", "description"),
            ("priority", "priority"),
            ("labelTypeIds", "labelTypeIds"),
            ("externalId", "externalId"),
        ):
            value = getattr(self, source)
            if value is not None:
                data[target] = value
        if self.assigneeUserId:
            data["assignedTo"] = {"userId": self.assigneeUserId}
        elif self.assigneeMachineUserId:
            data["assignedTo"] = {"machineUserId": self.assigneeMachineUserId}
        return data


class ReplyToThreadPayload(PlainActionPayload):
    threadId: str
    textContent: str
    markdownContent: str | None = None


class AddThreadNotePayload(PlainActionPayload):
    threadId: str
    customerId: str | None = None
    text: str | None = None
    markdown: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "AddThreadNotePayload":
        if not (self.text or self.markdown):
            raise ValueError("provide text or markdown")
        return self


class ThreadIdPayload(PlainActionPayload):
    threadId: str


class AssignThreadPayload(PlainActionPayload):
    threadId: str
    userId: str | None = None
    machineUserId: str | None = None
    onlyIfUnassigned: bool | None = None

    @model_validator(mode="after")
    def _check(self) -> "AssignThreadPayload":
        if bool(self.userId) == bool(self.machineUserId):
            raise ValueError("provide exactly one of userId and machineUserId")
        return self


class ChangeThreadPriorityPayload(PlainActionPayload):
    threadId: str
    priority: int = Field(ge=0, le=3)
    onlyIfDefault: bool | None = None


class AddThreadLabelsPayload(PlainActionPayload):
    threadId: str
    labelTypeIds: list[str] = Field(min_length=1)


class SetThreadFieldsPayload(PlainActionPayload):
    MAX_FIELDS: ClassVar[int] = 25

    threadId: str
    fields: dict[str, Any] = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _parse(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("fields") is not None:
            return {**data, "fields": _parse_object(data["fields"])}
        return data

    @model_validator(mode="after")
    def _check(self) -> "SetThreadFieldsPayload":
        if len(self.fields) > self.MAX_FIELDS:
            raise ValueError(f"at most {self.MAX_FIELDS} fields per run")
        return self


class SendDiscussionMessagePayload(PlainActionPayload):
    discussionId: str
    markdownContent: str
