from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import AddThreadNotePayload
from plain.queries import CREATE_NOTE_MUTATION


class AddThreadNoteExecutor(AbstractPlainExecutor):
    ACTION_NAME = "add_thread_note"
    PAYLOAD_TYPE = AddThreadNotePayload
    PROGRESS_MESSAGE = "Adding note to Plain thread"
    PROGRESS_LABEL = "Adding note"

    async def perform(self, payload: AddThreadNotePayload) -> ActionResult:
        customer_id = payload.customerId or await self.client.get_thread_customer_id(
            payload.threadId
        )
        mutation_input = {"threadId": payload.threadId, "customerId": customer_id}
        if payload.text:
            mutation_input["text"] = payload.text
        if payload.markdown:
            mutation_input["markdown"] = payload.markdown
        result = await self.client.execute_mutation(
            CREATE_NOTE_MUTATION, mutation_input, "CreateNote", "createNote"
        )
        note = result.get("note") or {}
        return ActionResult(
            message=f"Added note {note.get('id')} to thread {payload.threadId}",
            status_label="Note added",
            output={"noteId": note.get("id"), "threadId": payload.threadId},
        )
