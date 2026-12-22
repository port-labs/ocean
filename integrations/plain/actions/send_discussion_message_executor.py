from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import SendDiscussionMessagePayload
from plain.queries import SEND_DISCUSSION_MESSAGE_MUTATION


class SendDiscussionMessageExecutor(AbstractPlainExecutor):
    """Posts a message in an existing discussion (Slack, email, Cursor, agent session)."""

    ACTION_NAME = "send_discussion_message"
    PAYLOAD_TYPE = SendDiscussionMessagePayload
    PROGRESS_MESSAGE = "Sending Plain discussion message"
    PROGRESS_LABEL = "Sending message"

    async def perform(self, payload: SendDiscussionMessagePayload) -> ActionResult:
        result = await self.client.execute_mutation(
            SEND_DISCUSSION_MESSAGE_MUTATION,
            {
                "discussionId": payload.discussionId,
                "markdownContent": payload.markdownContent,
            },
            "SendDiscussionMessage",
            "sendDiscussionMessage",
        )
        message = result.get("discussionMessage") or {}
        return ActionResult(
            message=f"Sent message {message.get('id')} in discussion {payload.discussionId}",
            status_label="Message sent",
            output={
                "messageId": message.get("id"),
                "discussionId": payload.discussionId,
            },
        )
