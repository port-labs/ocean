from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import MarkCustomerAsSpamPayload
from plain.queries import MARK_CUSTOMER_AS_SPAM_MUTATION


class MarkCustomerAsSpamExecutor(AbstractPlainExecutor):
    """Marks a customer as spam, which hides their threads from the inbox and metrics.

    Plain makes the mutation idempotent, so repeating it is safe.
    """

    ACTION_NAME = "mark_customer_as_spam"
    PAYLOAD_TYPE = MarkCustomerAsSpamPayload
    PROGRESS_MESSAGE = "Marking Plain customer as spam"
    PROGRESS_LABEL = "Marking as spam"

    async def perform(self, payload: MarkCustomerAsSpamPayload) -> ActionResult:
        customer_id = payload.customerId or await self.client.get_thread_customer_id(
            str(payload.threadId)
        )
        result = await self.client.execute_mutation(
            MARK_CUSTOMER_AS_SPAM_MUTATION,
            {"customerId": customer_id},
            "MarkCustomerAsSpam",
            "markCustomerAsSpam",
        )
        customer = result.get("customer") or {}
        output = {"customerId": customer.get("id") or customer_id}
        if payload.threadId:
            output["threadId"] = payload.threadId
        return ActionResult(
            message=f"Marked customer {output['customerId']} as spam",
            status_label="Marked as spam",
            output=output,
        )
