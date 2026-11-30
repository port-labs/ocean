from pydantic import ConfigDict
import httpx
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun
from pydantic import Field

from actions.abstract_executor import AbstractDevinExecutor, DevinApiError
from actions.utils import ensure_port_managed_session, upsert_raw_best_effort
from integration import ObjectKind
from port_ocean.core.handlers.actions.action_input import AbstractActionInput

ARCHIVING_STATUS_LABEL = "Archiving session"
SESSION_ARCHIVED_STATUS_LABEL = "Session archived"


class ArchiveSessionInputs(AbstractActionInput):
    sessionId: str = Field(min_length=1)


class ArchiveSessionExecutor(AbstractDevinExecutor):
    ACTION_NAME = "archive_session"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        return run.execution_properties.get("sessionId")

    async def execute(self, run: IntegrationRun) -> None:
        inputs = ArchiveSessionInputs.from_execution_properties(
            run.execution_properties
        )
        session_id = inputs.sessionId

        await ocean.port_client.post_run_log(
            run,
            f"Archiving Devin session {session_id}",
            status_label=ARCHIVING_STATUS_LABEL,
            should_raise=False,
        )
        try:
            current = await self.sessions.get(session_id)
            ensure_port_managed_session(current)
            session = await self.sessions.archive(session_id)
        except httpx.HTTPError as error:
            raise DevinApiError.from_http_error(
                error, f"Failed to archive Devin session {session_id}"
            ) from error

        await upsert_raw_best_effort(ObjectKind.SESSION, session.raw(), run)
        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Archived Devin session {session_id}",
            status_label=SESSION_ARCHIVED_STATUS_LABEL,
        )
