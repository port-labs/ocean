from port_ocean.core.models import IntegrationRun

from cursor_cloud_agents.actions.abstract_executor import AbstractCursorExecutor
from cursor_cloud_agents.actions.create_agent.context import CreateAgentContext
from cursor_cloud_agents.actions.create_agent.handlers import get_handler


class CreateAgentExecutor(AbstractCursorExecutor):
    """Executor for the `create_agent` action.

    Launches a new Cursor cloud agent with its initial prompt. Cursor's create
    endpoints always start a run and billable work immediately - there is no
    config-only create. v1 create requires `repository`, `config.repos`, or
    `config.env` in the merged request body (Port policy). v0 source requirements
    are enforced by Cursor.

    `apiVersion` selects the Cursor create endpoint (`v0` or `v1`). When
    `reportCompletion` is set, the Port run stays `IN_PROGRESS` until the agent
    run finishes: v0 uses webhooks (`CursorAgentWebhookProcessor`); v1 polls the
    run API until a terminal status.
    """

    ACTION_NAME = "create_agent"

    async def execute(self, run: IntegrationRun) -> None:
        ctx = CreateAgentContext.from_run(run)
        await get_handler(ctx.api_version).execute(self, ctx)
