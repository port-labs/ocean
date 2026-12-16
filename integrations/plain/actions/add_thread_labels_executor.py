from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import AddThreadLabelsPayload
from plain.queries import ADD_LABELS_MUTATION


class AddThreadLabelsExecutor(AbstractPlainExecutor):
    ACTION_NAME = "add_thread_labels"
    PAYLOAD_TYPE = AddThreadLabelsPayload
    PROGRESS_MESSAGE = "Adding labels to Plain thread"
    PROGRESS_LABEL = "Adding labels"

    async def perform(self, payload: AddThreadLabelsPayload) -> ActionResult:
        await self.client.execute_mutation(
            ADD_LABELS_MUTATION,
            {"threadId": payload.threadId, "labelTypeIds": payload.labelTypeIds},
            "AddLabels",
            "addLabels",
        )
        return ActionResult(
            message=f"Added {len(payload.labelTypeIds)} label(s) to thread {payload.threadId}",
            status_label="Labels added",
            output={"threadId": payload.threadId, "labelTypeIds": payload.labelTypeIds},
        )
