from actions.abstract_plain_executor import AbstractPlainExecutor, ActionResult
from actions.exceptions import PlainActionError
from actions.payloads import LinkThreadPayload
from plain.exceptions import PlainMutationError
from plain.queries import CREATE_THREAD_LINK_MUTATION

LINK_ALREADY_EXISTS_CODE = "thread_link_already_exists"


class LinkThreadExecutor(AbstractPlainExecutor):
    """Link a thread to an external entity.

    Plain has no update mutation for links. Linking again to the same entity with
    the same link type returns the existing link, so the action is safe to repeat.
    """

    ACTION_NAME = "link_thread"
    PAYLOAD_TYPE = LinkThreadPayload
    PROGRESS_MESSAGE = "Linking Plain thread"
    PROGRESS_LABEL = "Linking"

    async def perform(self, payload: LinkThreadPayload) -> ActionResult:
        target = payload.target_description()
        try:
            result = await self.client.execute_mutation(
                CREATE_THREAD_LINK_MUTATION,
                payload.to_input(),
                "CreateThreadLink",
                "createThreadLink",
            )
        except PlainMutationError as error:
            if error.code != LINK_ALREADY_EXISTS_CODE:
                raise
            raise PlainActionError(
                f"Thread {payload.threadId} is already linked to {target} with a "
                "different link type. Plain cannot change the type of an existing "
                "link."
            ) from error
        link = result.get("threadLink") or {}
        return ActionResult(
            message=f"Linked thread {payload.threadId} to {target}",
            status_label="Thread linked",
            output={
                "threadId": payload.threadId,
                "threadLinkId": link.get("id"),
                "sourceType": link.get("sourceType"),
                "sourceId": link.get("sourceId"),
                "url": link.get("url"),
                "linkType": link.get("linkType"),
            },
        )
