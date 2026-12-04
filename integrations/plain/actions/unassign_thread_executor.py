from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import ThreadIdPayload
from plain.queries import UNASSIGN_THREAD_MUTATION


class UnassignThreadExecutor(AbstractPlainExecutor):
    ACTION_NAME = "unassign_thread"
    PAYLOAD_TYPE = ThreadIdPayload
    PROGRESS_MESSAGE = "Unassigning Plain thread"
    PROGRESS_LABEL = "Unassigning"

    async def perform(self, payload: ThreadIdPayload) -> ActionResult:
        result = await self.client.execute_mutation(
            UNASSIGN_THREAD_MUTATION,
            {"threadId": payload.threadId},
            "UnassignThread",
            "unassignThread",
        )
        thread = result.get("thread") or {}
        return ActionResult(
            message=f"Unassigned thread {payload.threadId}",
            status_label="Thread unassigned",
            output={
                "threadId": payload.threadId,
                "status": thread.get("status"),
            },
        )
