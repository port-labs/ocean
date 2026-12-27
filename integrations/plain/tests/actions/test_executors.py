import asyncio
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from actions.add_thread_labels_executor import AddThreadLabelsExecutor
from actions.add_thread_note_executor import AddThreadNoteExecutor
from actions.assign_thread_executor import AssignThreadExecutor
from actions.change_thread_priority_executor import ChangeThreadPriorityExecutor
from actions.create_thread_executor import CreateThreadExecutor
from actions.exceptions import PlainActionError
from plain.models import ThreadFieldSchema
from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from actions.link_thread_executor import LinkThreadExecutor
from actions.mark_thread_done_executor import MarkThreadDoneExecutor
from actions.mark_thread_todo_executor import MarkThreadTodoExecutor
from actions.registry import register_action_executors
from actions.reply_to_thread_executor import ReplyToThreadExecutor
from actions.send_discussion_message_executor import SendDiscussionMessageExecutor
from actions.set_thread_fields_executor import SetThreadFieldsExecutor
from actions.unassign_thread_executor import UnassignThreadExecutor
from plain.exceptions import PlainMutationError
from tests.actions.conftest import create_executor, make_run

_LINK = {
    "id": "threadLink_1",
    "sourceType": "jira_issue",
    "sourceId": "105477",
    "url": "https://x.atlassian.net/browse/PORT-1",
    "linkType": "RELATED_TO",
}

# (executor, props, mutation result, expected mutation input, expected output)
CASES: list[
    tuple[Any, dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]
] = [
    (
        CreateThreadExecutor,
        {"customerEmail": "a@b.c", "title": "Hi", "priority": 2},
        {"thread": {"id": "th_1", "ref": "T-1", "title": "Hi"}},
        {"customerIdentifier": {"emailAddress": "a@b.c"}, "title": "Hi", "priority": 2},
        {"threadId": "th_1", "ref": "T-1", "title": "Hi"},
    ),
    (
        ReplyToThreadExecutor,
        {"threadId": "th_1", "textContent": "hello"},
        {},
        {"threadId": "th_1", "textContent": "hello"},
        {"threadId": "th_1"},
    ),
    (
        AddThreadNoteExecutor,
        {"threadId": "th_1", "text": "note"},
        {"note": {"id": "n_1"}},
        {"threadId": "th_1", "customerId": "c_1", "text": "note"},
        {"noteId": "n_1", "threadId": "th_1"},
    ),
    (
        MarkThreadDoneExecutor,
        {"threadId": "th_1"},
        {"thread": {"status": "DONE"}},
        {"threadId": "th_1"},
        {"threadId": "th_1", "status": "DONE"},
    ),
    (
        MarkThreadTodoExecutor,
        {"threadId": "th_1"},
        {"thread": {"status": "TODO"}},
        {"threadId": "th_1"},
        {"threadId": "th_1", "status": "TODO"},
    ),
    (
        UnassignThreadExecutor,
        {"threadId": "th_1"},
        {"thread": {"status": "TODO"}},
        {"threadId": "th_1"},
        {"threadId": "th_1", "status": "TODO"},
    ),
    (
        AssignThreadExecutor,
        {"threadId": "th_1", "userId": "u_1", "onlyIfUnassigned": True},
        {},
        {"threadId": "th_1", "userId": "u_1", "onlyIfUnassigned": True},
        {"threadId": "th_1", "assigneeId": "u_1"},
    ),
    (
        ChangeThreadPriorityExecutor,
        {"threadId": "th_1", "priority": 0},
        {},
        {"threadId": "th_1", "priority": 0},
        {"threadId": "th_1", "priority": 0},
    ),
    (
        AddThreadLabelsExecutor,
        {"threadId": "th_1", "labelTypeIds": ["lt_1"]},
        {},
        {"threadId": "th_1", "labelTypeIds": ["lt_1"]},
        {"threadId": "th_1", "labelTypeIds": ["lt_1"]},
    ),
    (
        LinkThreadExecutor,
        {"threadId": "th_1", "jiraIssueId": "105477"},
        {"threadLink": {**_LINK}},
        {"threadId": "th_1", "jiraIssue": {"jiraIssueId": "105477"}},
        {
            "threadId": "th_1",
            "threadLinkId": "threadLink_1",
            "sourceType": "jira_issue",
            "sourceId": "105477",
            "url": "https://x.atlassian.net/browse/PORT-1",
            "linkType": "RELATED_TO",
        },
    ),
    (
        SendDiscussionMessageExecutor,
        {"discussionId": "d_1", "markdownContent": "hi"},
        {"discussionMessage": {"id": "dm_1"}},
        {"discussionId": "d_1", "markdownContent": "hi"},
        {"messageId": "dm_1", "discussionId": "d_1"},
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "executor_cls,props,result,expected_input,expected_output", CASES
)
async def test_happy_path(
    executor_cls: Any,
    props: dict[str, Any],
    result: dict[str, Any],
    expected_input: dict[str, Any],
    expected_output: dict[str, Any],
    mock_port_client: MagicMock,
    mock_plain_client: MagicMock,
) -> None:
    mock_plain_client.execute_mutation.return_value = result
    executor = create_executor(executor_cls, mock_plain_client)
    run = make_run(executor.ACTION_NAME, props)
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)

    assert mock_plain_client.execute_mutation.await_args.args[1] == expected_input
    assert run.output == expected_output
    mock_port_client.report_run_completed.assert_awaited_once()
    assert mock_port_client.report_run_completed.await_args.kwargs["success"] is True


@pytest.mark.asyncio
async def test_set_thread_fields_uses_schema_lookup(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_thread_field_schemas.return_value = {
        "severity": ThreadFieldSchema(
            key="severity", type="ENUM", enumValues=["low", "high"]
        ),
        "escalated": ThreadFieldSchema(key="escalated", type="BOOL", enumValues=[]),
    }
    executor = create_executor(SetThreadFieldsExecutor, mock_plain_client)
    run = make_run(
        "set_thread_fields",
        {"threadId": "th_1", "fields": {"severity": "high", "escalated": "false"}},
    )
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)

    sent = mock_plain_client.execute_mutation.await_args.args[1]
    assert sent == {
        "inputs": [
            {
                "identifier": {"threadId": "th_1", "key": "severity"},
                "type": "ENUM",
                "stringValue": "high",
            },
            {
                "identifier": {"threadId": "th_1", "key": "escalated"},
                "type": "BOOL",
                "booleanValue": False,
            },
        ]
    }
    assert run.output == {"threadId": "th_1", "fields": ["severity", "escalated"]}


@pytest.mark.asyncio
async def test_set_thread_fields_unknown_key_fails_before_mutation(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    executor = create_executor(SetThreadFieldsExecutor, mock_plain_client)
    run = make_run("set_thread_fields", {"threadId": "th_1", "fields": {"nope": 1}})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(InvalidActionParametersError, match="Unknown thread field"):
            await executor.execute(run)
    mock_plain_client.execute_mutation.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_thread_resolves_thread_fields(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_thread_field_schemas.return_value = {
        "escalated": ThreadFieldSchema(key="escalated", type="BOOL", enumValues=[])
    }
    mock_plain_client.execute_mutation.return_value = {"thread": {"id": "th_1"}}
    executor = create_executor(CreateThreadExecutor, mock_plain_client)
    run = make_run(
        "create_thread",
        {"customerId": "c_1", "threadFields": {"escalated": True}},
    )
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)
    sent = mock_plain_client.execute_mutation.await_args.args[1]
    assert sent["threadFields"] == [
        {"key": "escalated", "type": "BOOL", "booleanValue": True}
    ]


@pytest.mark.asyncio
async def test_note_uses_given_customer_without_lookup(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.return_value = {"note": {"id": "n_1"}}
    executor = create_executor(AddThreadNoteExecutor, mock_plain_client)
    run = make_run(
        "add_thread_note", {"threadId": "th_1", "customerId": "c_9", "markdown": "*x*"}
    )
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)
    mock_plain_client.get_thread_customer_id.assert_not_awaited()
    assert mock_plain_client.execute_mutation.await_args.args[1]["customerId"] == "c_9"


@pytest.mark.asyncio
async def test_mutation_error_becomes_action_error_with_permission(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.side_effect = PlainMutationError(
        {
            "message": "Forbidden",
            "code": "forbidden",
            "permissionDenials": [{"permission": "thread:setStatus"}],
        }
    )
    executor = create_executor(MarkThreadDoneExecutor, mock_plain_client)
    run = make_run("mark_thread_done", {"threadId": "th_1"})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(PlainActionError, match='missing the "thread:setStatus"'):
            await executor.execute(run)
    mock_port_client.report_run_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_link_thread_existing_link_with_other_type_gives_clear_error(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.side_effect = PlainMutationError(
        {"message": "Thread link already exists", "code": "thread_link_already_exists"}
    )
    executor = create_executor(LinkThreadExecutor, mock_plain_client)
    run = make_run(
        "link_thread",
        {"threadId": "th_1", "plainThreadId": "th_2", "linkType": "MERGED_INTO"},
    )
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(
            PlainActionError, match="already linked to Plain thread th_2.*different"
        ):
            await executor.execute(run)
    mock_port_client.report_run_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_link_thread_other_mutation_errors_keep_their_message(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.side_effect = PlainMutationError(
        {
            "message": "Forbidden",
            "code": "forbidden",
            "permissionDenials": [{"permission": "threadLink:create"}],
        }
    )
    executor = create_executor(LinkThreadExecutor, mock_plain_client)
    run = make_run("link_thread", {"threadId": "th_1", "jiraIssueId": "1"})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(PlainActionError, match='missing the "threadLink:create"'):
            await executor.execute(run)


@pytest.mark.asyncio
async def test_invalid_inputs_raise(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    executor = create_executor(ReplyToThreadExecutor, mock_plain_client)
    run = make_run("reply_to_thread", {"threadId": "th_1"})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(InvalidActionParametersError):
            await executor.execute(run)


@pytest.mark.asyncio
async def test_rate_limit_hooks_never_pause(mock_plain_client: MagicMock) -> None:
    from plain.rate_limit_wrapper import PlainRateLimitWrapper

    mock_plain_client.rate_limiter = PlainRateLimitWrapper()
    executor = create_executor(MarkThreadDoneExecutor, mock_plain_client)
    run = make_run("mark_thread_done", {"threadId": "th_1"})
    # Ocean's centralized limiter paces every request; the executor never pauses.
    assert await executor.is_close_to_rate_limit(run) is False
    assert await executor.get_remaining_seconds_until_rate_limit(run) == 0.0


def test_registry_registers_every_spec_action() -> None:
    import json
    from pathlib import Path

    spec = json.loads(Path(".port/spec.json").read_text())
    expected = {action["name"] for action in spec["actions"]}
    registered: list[Any] = []
    with (
        patch("actions.registry.ocean", new=MagicMock()) as mock_ocean,
        patch("actions.abstract_plain_executor.PlainClient"),
    ):
        mock_ocean.register_action_executor.side_effect = registered.append
        register_action_executors()
    assert {executor.ACTION_NAME for executor in registered} == expected
    assert len(registered) == len(expected)


@pytest.mark.asyncio
async def test_missing_read_permission_fails_the_run_cleanly(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    from port_ocean.exceptions.core import OceanAbortException

    mock_plain_client.get_thread_customer_id.side_effect = OceanAbortException(
        'The Plain API key is missing the "customer:read" permission'
    )
    executor = create_executor(AddThreadNoteExecutor, mock_plain_client)
    run = make_run("add_thread_note", {"threadId": "th_1", "text": "x"})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(PlainActionError, match="customer:read"):
            await executor.execute(run)


@pytest.mark.asyncio
async def test_reply_internal_error_adds_delivery_hint(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.side_effect = PlainMutationError(
        {"message": "Unexpected error.", "code": "internal"}
    )
    executor = create_executor(ReplyToThreadExecutor, mock_plain_client)
    run = make_run("reply_to_thread", {"threadId": "th_1", "textContent": "hi"})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(PlainActionError, match="archived") as raised:
            await executor.execute(run)
    assert "Unexpected error" in str(raised.value)
    assert raised.value.status_label == "Delivery failed"


@pytest.mark.asyncio
async def test_reply_other_errors_have_no_delivery_hint(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.side_effect = PlainMutationError(
        {"message": "Thread is locked", "code": "forbidden"}
    )
    executor = create_executor(ReplyToThreadExecutor, mock_plain_client)
    run = make_run("reply_to_thread", {"threadId": "th_1", "textContent": "hi"})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(PlainActionError) as raised:
            await executor.execute(run)
    assert "archived" not in str(raised.value)


@pytest.mark.asyncio
async def test_partition_key_is_thread_id() -> None:
    run = make_run("mark_thread_done", {"threadId": "th_1"})
    assert await MarkThreadDoneExecutor()._get_partition_key(run) == "th_1"


@pytest.mark.asyncio
async def test_partition_key_is_none_without_thread_id() -> None:
    run = make_run("create_thread", {"title": "t"})
    assert await CreateThreadExecutor()._get_partition_key(run) is None


@pytest.mark.asyncio
async def test_a_mutation_resend_is_reported_on_the_run(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    from plain.client import mutation_retry_listener

    async def rate_limited_then_ok(*args: Any, **kwargs: Any) -> dict[str, Any]:
        reporter = mutation_retry_listener.get()
        assert reporter is not None
        reporter.report(8.0, 1)
        return {}

    mock_plain_client.execute_mutation.side_effect = rate_limited_then_ok
    executor = create_executor(MarkThreadDoneExecutor, mock_plain_client)
    run = make_run("mark_thread_done", {"threadId": "th_1"})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)
    messages = [call.args[1] for call in mock_port_client.post_run_log.await_args_list]
    assert "Plain rate limited the request; retrying in 8s (retry 1 of 3)" in messages
    retry_call = mock_port_client.post_run_log.await_args_list[-1]
    assert retry_call.kwargs["level"] == "WARNING"
    # The retry log leaves the run's label alone.
    assert "status_label" not in retry_call.kwargs
    assert retry_call.kwargs["should_raise"] is False
    # The listener is scoped to the run.
    assert mutation_retry_listener.get() is None


def _record_order(mock_port_client: MagicMock, retry_log_delay: float) -> list[str]:
    events: list[str] = []

    async def post_run_log(run: Any, message: str, **kwargs: Any) -> None:
        if message.startswith("Plain rate limited"):
            await asyncio.sleep(retry_log_delay)
            events.append(f"retry-log label={kwargs.get('status_label')}")
        else:
            events.append(f"log label={kwargs.get('status_label')}")

    async def report_run_completed(run: Any, **kwargs: Any) -> None:
        events.append(f"completed label={kwargs.get('status_label')}")

    mock_port_client.post_run_log.side_effect = post_run_log
    mock_port_client.report_run_completed.side_effect = report_run_completed
    return events


@pytest.mark.asyncio
async def test_a_late_retry_log_lands_before_the_run_completes(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    from plain.client import mutation_retry_listener

    events = _record_order(mock_port_client, retry_log_delay=0.05)

    async def rate_limited_then_ok(*args: Any, **kwargs: Any) -> dict[str, Any]:
        reporter = mutation_retry_listener.get()
        assert reporter is not None
        # The resend succeeds while both reports are still being sent.
        reporter.report(8.0, 1)
        reporter.report(8.0, 2)
        return {}

    mock_plain_client.execute_mutation.side_effect = rate_limited_then_ok
    executor = create_executor(MarkThreadDoneExecutor, mock_plain_client)
    run = make_run("mark_thread_done", {"threadId": "th_1"})
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)
    assert [event.split()[0] for event in events] == [
        "log",
        "retry-log",
        "retry-log",
        "completed",
    ]
    messages = [call.args[1] for call in mock_port_client.post_run_log.await_args_list]
    assert [m for m in messages if m.startswith("Plain rate limited")] == [
        "Plain rate limited the request; retrying in 8s (retry 1 of 3)",
        "Plain rate limited the request; retrying in 8s (retry 2 of 3)",
    ]


@pytest.mark.asyncio
async def test_a_retry_log_never_replaces_the_final_label(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    from plain.client import mutation_retry_listener

    # A retry log that outlasts the drain timeout is dropped, not sent late.
    events = _record_order(mock_port_client, retry_log_delay=60)

    async def rate_limited_then_ok(*args: Any, **kwargs: Any) -> dict[str, Any]:
        reporter = mutation_retry_listener.get()
        assert reporter is not None
        reporter.report(8.0, 1)
        return {}

    mock_plain_client.execute_mutation.side_effect = rate_limited_then_ok
    executor = create_executor(MarkThreadDoneExecutor, mock_plain_client)
    run = make_run("mark_thread_done", {"threadId": "th_1"})
    with (
        patch("actions.abstract_plain_executor.ocean") as mock_ocean,
        patch("plain.client.RETRY_REPORT_DRAIN_TIMEOUT_SECONDS", 0.01),
    ):
        mock_ocean.port_client = mock_port_client
        await asyncio.wait_for(executor.execute(run), timeout=5)
    await asyncio.sleep(0.05)
    # The run's final event is its completion, and no retry log carries a label.
    assert events[-1] == "completed label=Thread done"
    assert not any(e.startswith("retry-log") for e in events)
    for call in mock_port_client.post_run_log.await_args_list:
        if call.args[1].startswith("Plain rate limited"):
            assert "status_label" not in call.kwargs
