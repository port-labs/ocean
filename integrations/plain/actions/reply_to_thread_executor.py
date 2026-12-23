from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.exceptions import PlainActionError
from actions.payloads import ReplyToThreadPayload
from plain.exceptions import PlainMutationError
from plain.queries import REPLY_TO_THREAD_MUTATION

_DELIVERY_HINT = (
    "Plain could not deliver the reply. Check that the thread's channel "
    "(for example the Slack channel) is still active and not archived."
)


class ReplyToThreadExecutor(AbstractPlainExecutor):
    """Sends a customer-facing reply on the thread's channel."""

    ACTION_NAME = "reply_to_thread"
    PAYLOAD_TYPE = ReplyToThreadPayload
    PROGRESS_MESSAGE = "Replying to Plain thread"
    PROGRESS_LABEL = "Sending reply"

    async def perform(self, payload: ReplyToThreadPayload) -> ActionResult:
        mutation_input = {
            "threadId": payload.threadId,
            "textContent": payload.textContent,
        }
        if payload.markdownContent:
            mutation_input["markdownContent"] = payload.markdownContent
        try:
            await self.client.execute_mutation(
                REPLY_TO_THREAD_MUTATION,
                mutation_input,
                "ReplyToThread",
                "replyToThread",
            )
        except PlainMutationError as error:
            # Plain reports channel delivery failures (such as an archived Slack
            # channel) only as a generic internal error.
            if error.code == "internal":
                raise PlainActionError(
                    f"{error}. {_DELIVERY_HINT}", status_label="Delivery failed"
                ) from error
            raise
        return ActionResult(
            message=f"Replied to thread {payload.threadId}",
            status_label="Reply sent",
            output={"threadId": payload.threadId},
        )
