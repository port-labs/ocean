from typing import Any

from port_ocean.exceptions.core import OceanAbortException

from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.exceptions import PlainActionError
from actions.payloads import SendDiscussionMessagePayload
from plain.exceptions import PlainGraphQLError, PlainHTTPError, PlainMutationError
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

        sent: dict[str, Any] = {}
        failed: dict[str, str] = {}
        for discussion in discussions:
            discussion_id = str(discussion["id"])
            try:
                message = await self._send(discussion_id, markdown_content)
            except OceanAbortException:
                # A missing permission: every other discussion would fail the same way.
                raise
            except (PlainMutationError, PlainGraphQLError, PlainHTTPError) as error:
                failed[discussion_id] = str(error)
                continue
            sent[discussion_id] = message.get("id")

        if failed:
            # Messages that went out can't be recalled, so say exactly which ones.
            raise PlainActionError(
                f"Sent the message to {len(sent)} of {len(discussions)} open Slack "
                f"discussions on thread {thread_id}. "
                f"Sent: {', '.join(sent) or 'none'}. "
                "Failed: " + "; ".join(f"{id_}: {why}" for id_, why in failed.items())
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
