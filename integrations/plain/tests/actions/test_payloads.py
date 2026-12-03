import pytest

from actions.exceptions import InvalidPlainActionInputError
from actions.payloads import (
    AddThreadNotePayload,
    AssignThreadPayload,
    ChangeThreadPriorityPayload,
    CreateThreadPayload,
    SetThreadFieldsPayload,
)


def test_create_thread_requires_exactly_one_customer_identifier() -> None:
    with pytest.raises(InvalidPlainActionInputError, match="exactly one"):
        CreateThreadPayload.from_execution_properties({"title": "t"})
    with pytest.raises(InvalidPlainActionInputError, match="exactly one"):
        CreateThreadPayload.from_execution_properties(
            {"customerId": "c_1", "customerEmail": "a@b.c"}
        )


def test_create_thread_input_mapping() -> None:
    payload = CreateThreadPayload.from_execution_properties(
        {
            "customerEmail": "a@b.c",
            "title": "Hi",
            "priority": 1,
            "assigneeUserId": "u_1",
            "threadFields": '{"severity": "high"}',
        }
    )
    assert payload.threadFields == {"severity": "high"}
    assert payload.to_input() == {
        "customerIdentifier": {"emailAddress": "a@b.c"},
        "title": "Hi",
        "priority": 1,
        "assignedTo": {"userId": "u_1"},
    }


def test_priority_range() -> None:
    with pytest.raises(InvalidPlainActionInputError):
        ChangeThreadPriorityPayload.from_execution_properties(
            {"threadId": "th_1", "priority": 4}
        )


def test_assign_requires_exactly_one_assignee() -> None:
    with pytest.raises(InvalidPlainActionInputError):
        AssignThreadPayload.from_execution_properties({"threadId": "th_1"})
    with pytest.raises(InvalidPlainActionInputError):
        AssignThreadPayload.from_execution_properties(
            {"threadId": "th_1", "userId": "u", "machineUserId": "m"}
        )


def test_note_requires_text_or_markdown() -> None:
    with pytest.raises(InvalidPlainActionInputError, match="text or markdown"):
        AddThreadNotePayload.from_execution_properties({"threadId": "th_1"})


def test_set_fields_limits() -> None:
    with pytest.raises(InvalidPlainActionInputError):
        SetThreadFieldsPayload.from_execution_properties(
            {"threadId": "th_1", "fields": {}}
        )
    with pytest.raises(InvalidPlainActionInputError, match="at most 25"):
        SetThreadFieldsPayload.from_execution_properties(
            {"threadId": "th_1", "fields": {f"k{n}": n for n in range(26)}}
        )
