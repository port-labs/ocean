from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import ThreadIdPayload
from plain.queries import MARK_THREAD_AS_DONE_MUTATION


class MarkThreadDoneExecutor(AbstractPlainExecutor):
    ACTION_NAME = "mark_thread_done"
    PAYLOAD_TYPE = ThreadIdPayload
    PROGRESS_MESSAGE = "Marking Plain thread as done"
    PROGRESS_LABEL = "Marking done"

    async def perform(self, payload: ThreadIdPayload) -> ActionResult:
        result = await self.client.execute_mutation(
            MARK_THREAD_AS_DONE_MUTATION,
            {"threadId": payload.threadId},
            "MarkThreadAsDone",
            "markThreadAsDone",
        )
        thread = result.get("thread") or {}
        return ActionResult(
            message=f"Marked thread {payload.threadId} as done",
            status_label="Thread done",
            output={
                "threadId": payload.threadId,
                "status": thread.get("status"),
            },
        )
