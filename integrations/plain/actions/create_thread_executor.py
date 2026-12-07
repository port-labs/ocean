from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import CreateThreadPayload
from actions.utils.thread_fields import build_field_values
from plain.queries import CREATE_THREAD_MUTATION


class CreateThreadExecutor(AbstractPlainExecutor):
    ACTION_NAME = "create_thread"
    PAYLOAD_TYPE = CreateThreadPayload
    PROGRESS_MESSAGE = "Creating Plain thread"
    PROGRESS_LABEL = "Creating thread"

    async def perform(self, payload: CreateThreadPayload) -> ActionResult:
        mutation_input = payload.to_input()
        if payload.threadFields:
            schemas = await self.client.get_thread_field_schemas()
            mutation_input["threadFields"] = build_field_values(
                schemas, payload.threadFields
            )
        result = await self.client.execute_mutation(
            CREATE_THREAD_MUTATION, mutation_input, "CreateThread", "createThread"
        )
        thread = result.get("thread") or {}
        return ActionResult(
            message=f"Created thread {thread.get('id')}",
            status_label="Thread created",
            output={
                "threadId": thread.get("id"),
                "ref": thread.get("ref"),
                "title": thread.get("title"),
            },
        )
