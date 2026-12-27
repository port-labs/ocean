import json
from typing import Any, ClassVar, Literal

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from pydantic import Field, model_validator


def _parse_object(value: Any) -> Any:
    """Port can deliver object inputs either as a dict or a JSON string."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError as error:
            raise ValueError("must be a JSON object") from error
    return value


class CreateThreadPayload(AbstractActionInput):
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


class ReplyToThreadPayload(AbstractActionInput):
    threadId: str
    textContent: str
    markdownContent: str | None = None


class AddThreadNotePayload(AbstractActionInput):
    threadId: str
    customerId: str | None = None
    text: str | None = None
    markdown: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "AddThreadNotePayload":
        if not (self.text or self.markdown):
            raise ValueError("provide text or markdown")
        return self


class ThreadIdPayload(AbstractActionInput):
    threadId: str


class AssignThreadPayload(AbstractActionInput):
    threadId: str
    userId: str | None = None
    machineUserId: str | None = None
    onlyIfUnassigned: bool | None = None

    @model_validator(mode="after")
    def _check(self) -> "AssignThreadPayload":
        if bool(self.userId) == bool(self.machineUserId):
            raise ValueError("provide exactly one of userId and machineUserId")
        return self


class ChangeThreadPriorityPayload(AbstractActionInput):
    threadId: str
    priority: int = Field(ge=0, le=3)
    onlyIfDefault: bool | None = None


class AddThreadLabelsPayload(AbstractActionInput):
    threadId: str
    labelTypeIds: list[str] = Field(min_length=1)


class SetThreadFieldsPayload(AbstractActionInput):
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


class SendDiscussionMessagePayload(AbstractActionInput):
    discussionId: str | None = None
    threadId: str | None = None
    markdownContent: str

    @model_validator(mode="after")
    def _check(self) -> "SendDiscussionMessagePayload":
        if bool(self.discussionId) == bool(self.threadId):
            raise ValueError("provide exactly one of discussionId or threadId")
        return self


class MarkCustomerAsSpamPayload(AbstractActionInput):
    customerId: str | None = None
    threadId: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "MarkCustomerAsSpamPayload":
        if bool(self.customerId) == bool(self.threadId):
            raise ValueError("provide exactly one of customerId or threadId")
        return self


class LinkThreadPayload(AbstractActionInput):
    """Link a thread to one external entity; Plain takes exactly one target."""

    threadId: str
    jiraIssueId: str | None = None
    linearIssueId: str | None = None
    linearIssueUrl: str | None = None
    plainThreadId: str | None = None
    plainTaskId: str | None = None
    sourceId: str | None = None
    sourceType: str | None = None
    # Only a Plain thread link has a choosable type.
    linkType: Literal["RELATED_TO", "MERGED_INTO"] | None = None

    @model_validator(mode="after")
    def _check(self) -> "LinkThreadPayload":
        if bool(self.linearIssueId) != bool(self.linearIssueUrl):
            raise ValueError("linearIssueId and linearIssueUrl must be set together")
        if bool(self.sourceId) != bool(self.sourceType):
            raise ValueError("sourceId and sourceType must be set together")
        targets = [
            self.jiraIssueId,
            self.linearIssueId,
            self.plainThreadId,
            self.plainTaskId,
            self.sourceId,
        ]
        if sum(1 for target in targets if target) != 1:
            raise ValueError(
                "provide exactly one target: jiraIssueId, linearIssueId with "
                "linearIssueUrl, plainThreadId, plainTaskId, or sourceId with "
                "sourceType"
            )
        if self.linkType and not self.plainThreadId:
            raise ValueError("linkType can only be set together with plainThreadId")
        return self

    def target_description(self) -> str:
        if self.jiraIssueId:
            return f"Jira issue {self.jiraIssueId}"
        if self.linearIssueId:
            return f"Linear issue {self.linearIssueId}"
        if self.plainThreadId:
            return f"Plain thread {self.plainThreadId}"
        if self.plainTaskId:
            return f"Plain task {self.plainTaskId}"
        return f"{self.sourceType} {self.sourceId}"

    def to_input(self) -> dict[str, Any]:
        mutation_input: dict[str, Any] = {"threadId": self.threadId}
        if self.jiraIssueId:
            mutation_input["jiraIssue"] = {"jiraIssueId": self.jiraIssueId}
        elif self.linearIssueId:
            mutation_input["linearIssue"] = {
                "linearIssueId": self.linearIssueId,
                "linearIssueUrl": self.linearIssueUrl,
            }
        elif self.plainThreadId:
            plain_thread: dict[str, Any] = {"plainThreadId": self.plainThreadId}
            if self.linkType:
                plain_thread["linkType"] = self.linkType
            mutation_input["plainThread"] = plain_thread
        elif self.plainTaskId:
            mutation_input["plainTask"] = {"plainTaskId": self.plainTaskId}
        else:
            mutation_input["sourceId"] = self.sourceId
            mutation_input["sourceType"] = self.sourceType
        return mutation_input
