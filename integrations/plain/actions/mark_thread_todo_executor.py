from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import ThreadIdPayload
from plain.queries import MARK_THREAD_AS_TODO_MUTATION


class MarkThreadTodoExecutor(AbstractPlainExecutor):
    ACTION_NAME = "mark_thread_todo"
    PAYLOAD_TYPE = ThreadIdPayload
    PROGRESS_MESSAGE = "Moving Plain thread to todo"
    PROGRESS_LABEL = "Marking todo"

    async def perform(self, payload: ThreadIdPayload) -> ActionResult:
        result = await self.client.execute_mutation(
            MARK_THREAD_AS_TODO_MUTATION,
            {"threadId": payload.threadId},
            "MarkThreadAsTodo",
            "markThreadAsTodo",
        )
        thread = result.get("thread") or {}
        return ActionResult(
            message=f"Moved thread {payload.threadId} to todo",
            status_label="Thread todo",
            output={
                "threadId": payload.threadId,
                "status": thread.get("status"),
            },
        )
