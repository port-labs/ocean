from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import MarkCustomerAsSpamPayload
from plain.exceptions import PlainMutationError
from plain.queries import MARK_CUSTOMER_AS_SPAM_MUTATION

ALREADY_MARKED_CODE = "customer_already_marked_as_spam"


class MarkCustomerAsSpamExecutor(AbstractPlainExecutor):
    """Marks a customer as spam, which hides their threads from the inbox and metrics.

    Plain rejects marking a customer that is already marked
    (``customer_already_marked_as_spam``). That counts as success here, so the action
    is safe to repeat.
    """

    ACTION_NAME = "mark_customer_as_spam"
    PAYLOAD_TYPE = MarkCustomerAsSpamPayload
    PROGRESS_MESSAGE = "Marking Plain customer as spam"
    PROGRESS_LABEL = "Marking as spam"

    async def perform(self, payload: MarkCustomerAsSpamPayload) -> ActionResult:
        customer_id = payload.customerId or await self.client.get_thread_customer_id(
            str(payload.threadId)
        )
        already_marked = False
        try:
            result = await self.client.execute_mutation(
                MARK_CUSTOMER_AS_SPAM_MUTATION,
                {"customerId": customer_id},
                "MarkCustomerAsSpam",
                "markCustomerAsSpam",
            )
        except PlainMutationError as error:
            if error.code != ALREADY_MARKED_CODE:
                raise
            already_marked = True
            result = {}
        customer = result.get("customer") or {}
        output: dict[str, str | bool] = {
            "customerId": customer.get("id") or customer_id,
            "alreadyMarkedAsSpam": already_marked,
        }
        if payload.threadId:
            output["threadId"] = payload.threadId
        return ActionResult(
            message=(
                f"Customer {output['customerId']} was already marked as spam"
                if already_marked
                else f"Marked customer {output['customerId']} as spam"
            ),
            status_label=(
                "Already marked as spam" if already_marked else "Marked as spam"
            ),
            output=output,
        )
