import pytest

from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from actions.payloads import (
    AddThreadNotePayload,
    AssignThreadPayload,
    ChangeThreadPriorityPayload,
    CreateThreadPayload,
    LinkThreadPayload,
    SetThreadFieldsPayload,
)


def test_create_thread_requires_exactly_one_customer_identifier() -> None:
    with pytest.raises(InvalidActionParametersError, match="exactly one"):
        CreateThreadPayload.from_execution_properties({"title": "t"})
    with pytest.raises(InvalidActionParametersError, match="exactly one"):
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
    with pytest.raises(InvalidActionParametersError):
        ChangeThreadPriorityPayload.from_execution_properties(
            {"threadId": "th_1", "priority": 4}
        )


def test_assign_requires_exactly_one_assignee() -> None:
    with pytest.raises(InvalidActionParametersError):
        AssignThreadPayload.from_execution_properties({"threadId": "th_1"})
    with pytest.raises(InvalidActionParametersError):
        AssignThreadPayload.from_execution_properties(
            {"threadId": "th_1", "userId": "u", "machineUserId": "m"}
        )


def test_note_requires_text_or_markdown() -> None:
    with pytest.raises(InvalidActionParametersError, match="text or markdown"):
        AddThreadNotePayload.from_execution_properties({"threadId": "th_1"})


def test_set_fields_limits() -> None:
    with pytest.raises(InvalidActionParametersError):
        SetThreadFieldsPayload.from_execution_properties(
            {"threadId": "th_1", "fields": {}}
        )
    with pytest.raises(InvalidActionParametersError, match="at most 25"):
        SetThreadFieldsPayload.from_execution_properties(
            {"threadId": "th_1", "fields": {f"k{n}": n for n in range(26)}}
        )


@pytest.mark.parametrize(
    "props,expected",
    [
        (
            {"jiraIssueId": "105477"},
            {"jiraIssue": {"jiraIssueId": "105477"}},
        ),
        (
            {"linearIssueId": "l_1", "linearIssueUrl": "https://linear.app/x/1"},
            {
                "linearIssue": {
                    "linearIssueId": "l_1",
                    "linearIssueUrl": "https://linear.app/x/1",
                }
            },
        ),
        (
            {"plainThreadId": "th_2", "linkType": "MERGED_INTO"},
            {"plainThread": {"plainThreadId": "th_2", "linkType": "MERGED_INTO"}},
        ),
        ({"plainThreadId": "th_2"}, {"plainThread": {"plainThreadId": "th_2"}}),
        ({"plainTaskId": "t_1"}, {"plainTask": {"plainTaskId": "t_1"}}),
        (
            {"sourceId": "42", "sourceType": "github_issue"},
            {"sourceId": "42", "sourceType": "github_issue"},
        ),
    ],
)
def test_link_thread_builds_the_input_for_each_target(
    props: dict[str, str], expected: dict[str, object]
) -> None:
    payload = LinkThreadPayload.from_execution_properties({"threadId": "th_1", **props})

    assert payload.to_input() == {"threadId": "th_1", **expected}


@pytest.mark.parametrize(
    "props",
    [
        {},
        {"jiraIssueId": "1", "plainTaskId": "t_1"},
        {"linearIssueId": "l_1"},
        {"linearIssueUrl": "https://linear.app/x/1"},
        {"sourceId": "42"},
        {"sourceType": "github_issue"},
        {"jiraIssueId": "1", "linkType": "RELATED_TO"},
        {"plainThreadId": "th_2", "linkType": "SUCCEEDED_BY"},
    ],
)
def test_link_thread_rejects_invalid_targets(props: dict[str, str]) -> None:
    with pytest.raises(InvalidActionParametersError):
        LinkThreadPayload.from_execution_properties({"threadId": "th_1", **props})
