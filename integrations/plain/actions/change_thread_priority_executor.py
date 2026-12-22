from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import ChangeThreadPriorityPayload
from plain.queries import CHANGE_THREAD_PRIORITY_MUTATION


class ChangeThreadPriorityExecutor(AbstractPlainExecutor):
    ACTION_NAME = "change_thread_priority"
    PAYLOAD_TYPE = ChangeThreadPriorityPayload
    PROGRESS_MESSAGE = "Changing Plain thread priority"
    PROGRESS_LABEL = "Setting priority"

    async def perform(self, payload: ChangeThreadPriorityPayload) -> ActionResult:
        mutation_input: dict[str, object] = {
            "threadId": payload.threadId,
            "priority": payload.priority,
        }
        if payload.onlyIfDefault is not None:
            mutation_input["onlyIfDefault"] = payload.onlyIfDefault
        await self.client.execute_mutation(
            CHANGE_THREAD_PRIORITY_MUTATION,
            mutation_input,
            "ChangeThreadPriority",
            "changeThreadPriority",
        )
        return ActionResult(
            message=f"Set priority of thread {payload.threadId} to {payload.priority}",
            status_label="Priority set",
            output={"threadId": payload.threadId, "priority": payload.priority},
        )
