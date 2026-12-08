from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.payloads import SetThreadFieldsPayload
from actions.utils.thread_fields import build_field_values
from plain.queries import BULK_UPSERT_THREAD_FIELDS_MUTATION


class SetThreadFieldsExecutor(AbstractPlainExecutor):
    """Creates or updates thread field values, typed from the workspace schema."""

    ACTION_NAME = "set_thread_fields"
    PAYLOAD_TYPE = SetThreadFieldsPayload
    PROGRESS_MESSAGE = "Setting Plain thread fields"
    PROGRESS_LABEL = "Setting fields"

    async def perform(self, payload: SetThreadFieldsPayload) -> ActionResult:
        schemas = await self.client.get_thread_field_schemas()
        values = build_field_values(schemas, payload.fields)
        inputs = [
            {
                "identifier": {"threadId": payload.threadId, "key": value.pop("key")},
                **value,
            }
            for value in values
        ]
        await self.client.execute_mutation(
            BULK_UPSERT_THREAD_FIELDS_MUTATION,
            {"inputs": inputs},
            "BulkUpsertThreadFields",
            "bulkUpsertThreadFields",
        )
        keys = list(payload.fields)
        return ActionResult(
            message=f"Set {len(keys)} field(s) on thread {payload.threadId}",
            status_label="Fields set",
            output={"threadId": payload.threadId, "fields": keys},
        )
