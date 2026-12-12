from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import AssignThreadPayload
from plain.queries import ASSIGN_THREAD_MUTATION


class AssignThreadExecutor(AbstractPlainExecutor):
    ACTION_NAME = "assign_thread"
    PAYLOAD_TYPE = AssignThreadPayload
    PROGRESS_MESSAGE = "Assigning Plain thread"
    PROGRESS_LABEL = "Assigning"

    async def perform(self, payload: AssignThreadPayload) -> ActionResult:
        mutation_input: dict[str, object] = {"threadId": payload.threadId}
        if payload.userId:
            mutation_input["userId"] = payload.userId
        else:
            mutation_input["machineUserId"] = payload.machineUserId
        if payload.onlyIfUnassigned is not None:
            mutation_input["onlyIfUnassigned"] = payload.onlyIfUnassigned
        await self.client.execute_mutation(
            ASSIGN_THREAD_MUTATION, mutation_input, "AssignThread", "assignThread"
        )
        assignee = payload.userId or payload.machineUserId
        return ActionResult(
            message=f"Assigned thread {payload.threadId} to {assignee}",
            status_label="Thread assigned",
            output={"threadId": payload.threadId, "assigneeId": assignee},
        )
