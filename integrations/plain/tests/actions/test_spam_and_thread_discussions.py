"""mark_customer_as_spam and send_discussion_message with ``threadId``."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.exceptions.core import OceanAbortException
from pydantic import ValidationError

from actions.exceptions import PlainActionError
from actions.mark_customer_as_spam_executor import MarkCustomerAsSpamExecutor
from actions.payloads import MarkCustomerAsSpamPayload, SendDiscussionMessagePayload
from actions.send_discussion_message_executor import SendDiscussionMessageExecutor
from plain.exceptions import (
    PlainGraphQLError,
    PlainHTTPError,
    PlainMutationError,
    PlainRateLimitError,
)
from plain.models import ThreadDiscussion
from plain.queries import MARK_CUSTOMER_AS_SPAM_MUTATION
from tests.actions.conftest import create_executor, make_run
from tests.kind_helpers import make_client

SLACK = {"__typename": "ThreadDiscussionSlackChannelDetails"}
EMAIL = {"__typename": "ThreadDiscussionEmailChannelDetails"}


def _open_slack(discussion_id: str) -> ThreadDiscussion:
    return ThreadDiscussion.model_validate(
        {"id": discussion_id, "status": "OPEN", "channelDetails": SLACK}
    )


async def _run(executor: Any, run: Any, port_client: MagicMock) -> None:
    with patch("actions.abstract_plain_executor.ocean") as mock_ocean:
        mock_ocean.port_client = port_client
        await executor.execute(run)


# --- payloads -----------------------------------------------------------------


@pytest.mark.parametrize(
    "props",
    [{}, {"customerId": "c_1", "threadId": "th_1"}, {"customerId": ""}],
)
def test_mark_customer_as_spam_needs_exactly_one_target(props: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="exactly one of customerId or threadId"):
        MarkCustomerAsSpamPayload.model_validate(props)


@pytest.mark.parametrize(
    "props",
    [
        {"markdownContent": "hi"},
        {"markdownContent": "hi", "discussionId": "d_1", "threadId": "th_1"},
    ],
)
def test_send_discussion_message_needs_exactly_one_target(
    props: dict[str, Any],
) -> None:
    with pytest.raises(
        ValidationError, match="exactly one of discussionId or threadId"
    ):
        SendDiscussionMessagePayload.model_validate(props)


# --- mark_customer_as_spam ------------------------------------------------------


@pytest.mark.asyncio
async def test_mark_customer_as_spam_by_customer_id(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.return_value = {"customer": {"id": "c_9"}}
    executor = create_executor(MarkCustomerAsSpamExecutor, mock_plain_client)
    run = make_run("mark_customer_as_spam", {"customerId": "c_9"})
    await _run(executor, run, mock_port_client)

    mock_plain_client.execute_mutation.assert_awaited_once_with(
        MARK_CUSTOMER_AS_SPAM_MUTATION,
        {"customerId": "c_9"},
        "MarkCustomerAsSpam",
        "markCustomerAsSpam",
    )
    mock_plain_client.get_thread_customer_id.assert_not_awaited()
    assert run.output == {"customerId": "c_9", "alreadyMarkedAsSpam": False}


@pytest.mark.asyncio
async def test_mark_customer_as_spam_resolves_the_customer_from_a_thread(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.return_value = {"customer": {"id": "c_1"}}
    executor = create_executor(MarkCustomerAsSpamExecutor, mock_plain_client)
    run = make_run("mark_customer_as_spam", {"threadId": "th_1"})
    await _run(executor, run, mock_port_client)

    mock_plain_client.get_thread_customer_id.assert_awaited_once_with("th_1")
    assert mock_plain_client.execute_mutation.await_args.args[1] == {
        "customerId": "c_1"
    }
    assert run.output == {
        "customerId": "c_1",
        "alreadyMarkedAsSpam": False,
        "threadId": "th_1",
    }


@pytest.mark.asyncio
async def test_mark_customer_as_spam_succeeds_when_already_marked(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.side_effect = PlainMutationError(
        {
            "message": "Customer already marked as spam.",
            "type": "VALIDATION",
            "code": "customer_already_marked_as_spam",
        }
    )
    executor = create_executor(MarkCustomerAsSpamExecutor, mock_plain_client)
    run = make_run("mark_customer_as_spam", {"customerId": "c_9"})
    await _run(executor, run, mock_port_client)

    assert run.output == {"customerId": "c_9", "alreadyMarkedAsSpam": True}
    report = mock_port_client.report_run_completed.await_args.kwargs
    assert report["success"] is True
    assert "already marked as spam" in report["message"]


@pytest.mark.asyncio
async def test_mark_customer_as_spam_other_mutation_errors_still_fail(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.side_effect = PlainMutationError(
        {"message": "Customer not found.", "type": "VALIDATION", "code": "not_found"}
    )
    executor = create_executor(MarkCustomerAsSpamExecutor, mock_plain_client)
    run = make_run("mark_customer_as_spam", {"customerId": "c_9"})
    with pytest.raises(PlainActionError, match="Customer not found"):
        await _run(executor, run, mock_port_client)
    mock_port_client.report_run_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_mark_customer_as_spam_reports_a_missing_permission(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.side_effect = PlainMutationError(
        {
            "message": "Forbidden",
            "code": "forbidden",
            "permissionDenials": [{"permission": "customer:markSpam"}],
        }
    )
    executor = create_executor(MarkCustomerAsSpamExecutor, mock_plain_client)
    run = make_run("mark_customer_as_spam", {"customerId": "c_9"})
    with pytest.raises(PlainActionError, match='missing the "customer:markSpam"'):
        await _run(executor, run, mock_port_client)
    mock_port_client.report_run_completed.assert_not_awaited()


# --- send_discussion_message with threadId --------------------------------------


def _sender(mock_plain_client: MagicMock, outcomes: dict[str, Any]) -> None:
    async def execute_mutation(
        _query: str, variables: dict[str, Any], *_rest: Any
    ) -> dict[str, Any]:
        outcome = outcomes[variables["discussionId"]]
        if isinstance(outcome, Exception):
            raise outcome
        return {"discussionMessage": {"id": outcome}}

    mock_plain_client.execute_mutation = AsyncMock(side_effect=execute_mutation)


@pytest.mark.asyncio
async def test_send_to_thread_messages_every_open_slack_discussion(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(
        return_value=[_open_slack("d_1"), _open_slack("d_2")]
    )
    _sender(mock_plain_client, {"d_1": "m_1", "d_2": "m_2"})
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    await _run(executor, run, mock_port_client)

    mock_plain_client.get_open_slack_discussions.assert_awaited_once_with("th_1")
    sent = [c.args[1] for c in mock_plain_client.execute_mutation.await_args_list]
    assert sent == [
        {"discussionId": "d_1", "markdownContent": "ping"},
        {"discussionId": "d_2", "markdownContent": "ping"},
    ]
    assert run.output == {
        "threadId": "th_1",
        "discussionIds": ["d_1", "d_2"],
        "messageIds": ["m_1", "m_2"],
    }


@pytest.mark.asyncio
async def test_send_to_thread_with_no_open_slack_discussion_sends_nothing(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(return_value=[])
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    await _run(executor, run, mock_port_client)

    mock_plain_client.execute_mutation.assert_not_awaited()
    assert run.output == {"threadId": "th_1", "discussionIds": [], "messageIds": []}
    report = mock_port_client.report_run_completed.await_args
    assert report.kwargs["success"] is True
    assert "nothing was sent" in report.kwargs["message"]


@pytest.mark.asyncio
async def test_send_to_thread_partial_failure_sends_the_rest_and_fails_the_run(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(
        return_value=[_open_slack("d_1"), _open_slack("d_2"), _open_slack("d_3")]
    )
    _sender(
        mock_plain_client,
        {
            "d_1": "m_1",
            "d_2": PlainMutationError({"message": "channel_not_found", "code": "x"}),
            "d_3": "m_3",
        },
    )
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    with pytest.raises(PlainActionError) as raised:
        await _run(executor, run, mock_port_client)

    message = str(raised.value)
    assert "2 of 3 open Slack discussions" in message
    assert "Sent: d_1, d_3" in message
    assert "d_2: " in message
    assert mock_plain_client.execute_mutation.await_count == 3
    mock_port_client.report_run_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_to_thread_stops_on_a_missing_read_permission(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(
        side_effect=OceanAbortException(
            'The Plain API key is missing the "threadDiscussion:read" permission'
        )
    )
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    with pytest.raises(PlainActionError, match="threadDiscussion:read"):
        await _run(executor, run, mock_port_client)
    mock_plain_client.execute_mutation.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_by_discussion_id_is_unchanged(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.execute_mutation.return_value = {
        "discussionMessage": {"id": "m_1"}
    }
    mock_plain_client.get_open_slack_discussions = AsyncMock()
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"discussionId": "d_1", "markdownContent": "hi"}
    )
    await _run(executor, run, mock_port_client)

    mock_plain_client.get_open_slack_discussions.assert_not_awaited()
    assert run.output == {"messageId": "m_1", "discussionId": "d_1"}


@pytest.mark.asyncio
async def test_send_to_thread_stops_when_rate_limited_after_retries(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(
        return_value=[_open_slack("d_1"), _open_slack("d_2"), _open_slack("d_3")]
    )
    _sender(
        mock_plain_client,
        {"d_1": "m_1", "d_2": PlainRateLimitError(429, "slow down"), "d_3": "m_3"},
    )
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    with pytest.raises(PlainActionError) as raised:
        await _run(executor, run, mock_port_client)

    message = str(raised.value)
    assert "Stopped early: Plain is rate limiting requests" in message
    assert "Sent: d_1." in message
    assert "Not delivered (safe to retry with discussionId): d_2" in message
    assert "Not attempted: d_3." in message
    assert mock_plain_client.execute_mutation.await_count == 2


@pytest.mark.asyncio
async def test_send_to_thread_stops_on_a_missing_write_permission(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(
        return_value=[_open_slack("d_1"), _open_slack("d_2")]
    )
    _sender(
        mock_plain_client,
        {
            "d_1": PlainMutationError(
                {
                    "message": "Forbidden",
                    "code": "forbidden",
                    "permissionDenials": [
                        {"permission": "threadDiscussionMessage:create"}
                    ],
                }
            ),
            "d_2": "m_2",
        },
    )
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    with pytest.raises(PlainActionError) as raised:
        await _run(executor, run, mock_port_client)

    message = str(raised.value)
    assert "missing a permission" in message
    assert "Not attempted: d_2." in message
    assert mock_plain_client.execute_mutation.await_count == 1


@pytest.mark.asyncio
async def test_send_to_thread_reports_http_errors_as_unsure_and_continues(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(
        return_value=[_open_slack("d_1"), _open_slack("d_2")]
    )
    _sender(
        mock_plain_client, {"d_1": PlainHTTPError(502, "bad gateway"), "d_2": "m_2"}
    )
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    with pytest.raises(PlainActionError) as raised:
        await _run(executor, run, mock_port_client)

    message = str(raised.value)
    assert "Sent: d_2." in message
    assert (
        "Unsure, may have been delivered (check Slack before retrying): d_1" in message
    )
    assert "Not delivered" not in message
    assert mock_plain_client.execute_mutation.await_count == 2


@pytest.mark.asyncio
async def test_send_to_thread_keeps_the_sent_list_on_an_unexpected_error(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(
        return_value=[_open_slack("d_1"), _open_slack("d_2"), _open_slack("d_3")]
    )
    _sender(
        mock_plain_client,
        {"d_1": "m_1", "d_2": TimeoutError("timed out"), "d_3": "m_3"},
    )
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    with (
        patch("actions.send_discussion_message_executor.logger") as mock_logger,
        pytest.raises(PlainActionError) as raised,
    ):
        await _run(executor, run, mock_port_client)

    mock_logger.exception.assert_called_once()
    assert "d_2" in mock_logger.exception.call_args.args[0]
    message = str(raised.value)
    assert "Stopped early: an unexpected error" in message
    assert "Sent: d_1." in message
    assert "d_2: TimeoutError: timed out" in message
    assert "Not attempted: d_3." in message
    assert mock_plain_client.execute_mutation.await_count == 2


@pytest.mark.asyncio
async def test_send_to_thread_graphql_rejection_is_not_delivered_and_continues(
    mock_port_client: MagicMock, mock_plain_client: MagicMock
) -> None:
    mock_plain_client.get_open_slack_discussions = AsyncMock(
        return_value=[_open_slack("d_1"), _open_slack("d_2")]
    )
    _sender(
        mock_plain_client,
        {"d_1": PlainGraphQLError([{"message": "nope"}]), "d_2": "m_2"},
    )
    executor = create_executor(SendDiscussionMessageExecutor, mock_plain_client)
    run = make_run(
        "send_discussion_message", {"threadId": "th_1", "markdownContent": "ping"}
    )
    with pytest.raises(PlainActionError, match="Not delivered .*: d_1"):
        await _run(executor, run, mock_port_client)
    assert mock_plain_client.execute_mutation.await_count == 2


# --- client lookup --------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_open_slack_discussions_keeps_only_open_slack_ones() -> None:
    client = make_client()
    seen: dict[str, Any] = {}

    async def paginate_connection(
        query: str,
        operation_name: str,
        variables: dict[str, Any] | None,
        connection_path: str,
        *,
        after: str | None = None,
    ) -> Any:
        seen["operation_name"] = operation_name
        seen["variables"] = variables
        yield [
            {
                "id": "d_open_slack",
                "threadId": "th_1",
                "status": "OPEN",
                "channelDetails": SLACK,
            },
            {
                "id": "d_resolved_slack",
                "threadId": "th_1",
                "status": "RESOLVED",
                "channelDetails": SLACK,
            },
            {
                "id": "d_open_email",
                "threadId": "th_1",
                "status": "OPEN",
                "channelDetails": EMAIL,
            },
            {
                "id": "d_other_thread",
                "threadId": "th_2",
                "status": "OPEN",
                "channelDetails": SLACK,
            },
            {
                "id": "d_no_channel",
                "threadId": "th_1",
                "status": "OPEN",
                "channelDetails": None,
            },
        ]

    client.paginate_connection = paginate_connection  # type: ignore[method-assign]
    discussions = await client.get_open_slack_discussions("th_1")

    assert [d.id for d in discussions] == ["d_open_slack"]
    assert isinstance(discussions[0], ThreadDiscussion)
    assert seen["operation_name"] == "ThreadDiscussionStatuses"
    assert seen["variables"] == {"threadIds": ["th_1"]}
