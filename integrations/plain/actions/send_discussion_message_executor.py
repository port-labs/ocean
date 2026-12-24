from typing import Any

from loguru import logger
from port_ocean.exceptions.core import OceanAbortException

from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.exceptions import PlainActionError
from actions.payloads import SendDiscussionMessagePayload
from plain.exceptions import (
    PlainGraphQLError,
    PlainHTTPError,
    PlainMutationError,
    PlainRateLimitError,
)
from plain.queries import SEND_DISCUSSION_MESSAGE_MUTATION


class SendDiscussionMessageExecutor(AbstractPlainExecutor):
    """Posts a message in a discussion (Slack, email, Cursor, agent session).

    With ``threadId`` instead of ``discussionId`` the message goes to every open
    Slack discussion on that thread.
    """

    ACTION_NAME = "send_discussion_message"
    PAYLOAD_TYPE = SendDiscussionMessagePayload
    PROGRESS_MESSAGE = "Sending Plain discussion message"
    PROGRESS_LABEL = "Sending message"

    async def perform(self, payload: SendDiscussionMessagePayload) -> ActionResult:
        if payload.discussionId:
            message = await self._send(payload.discussionId, payload.markdownContent)
            return ActionResult(
                message=f"Sent message {message.get('id')} in discussion {payload.discussionId}",
                status_label="Message sent",
                output={
                    "messageId": message.get("id"),
                    "discussionId": payload.discussionId,
                },
            )
        return await self._send_to_thread(
            str(payload.threadId), payload.markdownContent
        )

    async def _send(self, discussion_id: str, markdown_content: str) -> dict[str, Any]:
        result = await self.client.execute_mutation(
            SEND_DISCUSSION_MESSAGE_MUTATION,
            {"discussionId": discussion_id, "markdownContent": markdown_content},
            "SendDiscussionMessage",
            "sendDiscussionMessage",
        )
        message = result.get("discussionMessage")
        return message if isinstance(message, dict) else {}

    async def _send_to_thread(
        self, thread_id: str, markdown_content: str
    ) -> ActionResult:
        discussions = await self.client.get_open_slack_discussions(thread_id)
        if not discussions:
            return ActionResult(
                message=f"Thread {thread_id} has no open Slack discussions; nothing was sent",
                status_label="Nothing to send",
                output={"threadId": thread_id, "discussionIds": [], "messageIds": []},
            )

        # Sent messages can't be recalled, so every discussion ends up in exactly
        # one group and a partial run says which.
        sent: dict[str, Any] = {}
        # Plain rejected the request, so the message was not delivered.
        failed: dict[str, str] = {}
        # The request may have been applied (timeout, 5xx), so it may be delivered.
        unsure: dict[str, str] = {}
        not_attempted: list[str] = []
        stop_reason: str | None = None

        for discussion in discussions:
            if stop_reason:
                not_attempted.append(discussion.id)
                continue
            try:
                message = await self._send(discussion.id, markdown_content)
            except PlainRateLimitError as error:
                # Plain rejects rate-limited requests before running them. The
                # retries are used up, so the others would only wait again.
                failed[discussion.id] = str(error)
                stop_reason = "Plain is rate limiting requests"
            except PlainMutationError as error:
                failed[discussion.id] = str(error)
                if error.permission_denials:
                    stop_reason = "the API key is missing a permission"
            except PlainGraphQLError as error:
                failed[discussion.id] = str(error)
            except OceanAbortException as error:
                failed[discussion.id] = str(error)
                stop_reason = "the API key is missing a permission"
            except PlainHTTPError as error:
                unsure[discussion.id] = str(error)
            except Exception as error:  # noqa: BLE001 - e.g. a timeout mid-run
                # Could be a timeout or a real bug; the run only reports it as
                # unsure, so keep the stack trace in the logs.
                logger.exception(
                    f"Unexpected error sending a message to Plain discussion "
                    f"{discussion.id} on thread {thread_id}",
                    discussion_id=discussion.id,
                    thread_id=thread_id,
                )
                unsure[discussion.id] = f"{type(error).__name__}: {error}"
                stop_reason = "an unexpected error"
            else:
                sent[discussion.id] = message.get("id")

        if failed or unsure or not_attempted:
            raise PlainActionError(
                self._partial_failure_message(
                    thread_id,
                    len(discussions),
                    sent,
                    failed,
                    unsure,
                    not_attempted,
                    stop_reason,
                )
            )
        return ActionResult(
            message=f"Sent the message to {len(sent)} open Slack discussion(s) on thread {thread_id}",
            status_label="Messages sent",
            output={
                "threadId": thread_id,
                "discussionIds": list(sent),
                "messageIds": list(sent.values()),
            },
        )

    @staticmethod
    def _partial_failure_message(
        thread_id: str,
        total: int,
        sent: dict[str, Any],
        failed: dict[str, str],
        unsure: dict[str, str],
        not_attempted: list[str],
        stop_reason: str | None,
    ) -> str:
        parts = [
            f"Sent the message to {len(sent)} of {total} open Slack discussions "
            f"on thread {thread_id}."
        ]
        if stop_reason:
            parts.append(f"Stopped early: {stop_reason}.")
        parts.append(f"Sent: {', '.join(sent) or 'none'}.")
        if failed:
            parts.append(
                "Not delivered (safe to retry with discussionId): "
                + "; ".join(f"{id_}: {why}" for id_, why in failed.items())
                + "."
            )
        if unsure:
            parts.append(
                "Unsure, may have been delivered (check Slack before retrying): "
                + "; ".join(f"{id_}: {why}" for id_, why in unsure.items())
                + "."
            )
        if not_attempted:
            parts.append(f"Not attempted: {', '.join(not_attempted)}.")
        return " ".join(parts)
