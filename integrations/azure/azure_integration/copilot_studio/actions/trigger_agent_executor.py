import re

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.identity_propagation.token_exchanger import resolve_user_token
from pydantic import Field, field_validator

from azure_integration.copilot_studio.helpers.exceptions import (
    CopilotStudioActionError,
)
from azure_integration.copilot_studio.clients.agent_conversation import (
    ask_agent,
)

ENVIRONMENT_ID_PATTERN = re.compile(
    r"(default-)?[0-9a-f]{8}-?([0-9a-f]{4}-?){3}[0-9a-f]{12}", re.IGNORECASE
)


class TriggerCopilotAgentInputs(AbstractActionInput):
    environmentId: str = Field(min_length=1)
    agentSchemaName: str = Field(min_length=1)
    message: str = Field(min_length=1)
    conversationId: str | None = None

    # The SDK builds the hostname it sends the user's token to from this value.
    @field_validator("environmentId")
    @classmethod
    def _check_environment_id(cls, value: str) -> str:
        if not ENVIRONMENT_ID_PATTERN.fullmatch(value):
            raise ValueError(f"'{value}' is not a Power Platform environment ID")
        return value


class TriggerCopilotAgentExecutor(AbstractExecutor):
    """Sends a message to a Copilot Studio agent as the user who triggered the run.

    There is no fallback to the integration's credentials: without a user token the run
    fails.
    """

    ACTION_NAME = "trigger_copilot_agent"
    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0.0

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        # Turns of one conversation must not overlap.
        conversation_id = run.execution_properties.get("conversationId")
        return str(conversation_id) if conversation_id else None

    async def execute(self, run: IntegrationRun) -> None:
        inputs = TriggerCopilotAgentInputs.from_execution_properties(
            run.execution_properties
        )
        if not isinstance(run, WorkflowNodeRun):
            raise CopilotStudioActionError(
                "Triggering a Copilot Studio agent is only supported from a workflow node."
            )
        user_token = await resolve_user_token(run)
        if not user_token:
            raise CopilotStudioActionError(
                "Triggering a Copilot Studio agent runs as the user who started the "
                "workflow. Enable identity propagation on this workflow node."
            )

        await ocean.port_client.post_run_log(
            run,
            f"Sending a message to agent {inputs.agentSchemaName}",
            should_raise=False,
        )
        reply = await ask_agent(
            user_token,
            inputs.environmentId,
            inputs.agentSchemaName,
            inputs.message,
            inputs.conversationId,
        )

        if reply.needs_sign_in:
            raise CopilotStudioActionError(
                "The agent asked you to sign in to one of its connections. Open the "
                "agent in Copilot Studio, connect it, and run the workflow again."
            )
        if not reply.texts:
            raise CopilotStudioActionError(
                "The agent did not answer with text. It may be waiting for an input or "
                "a connection that can only be given in a chat."
            )

        answer = "\n\n".join(reply.texts)
        # Lets the next workflow nodes use the answer and continue the conversation.
        run.output.update(reply=answer, conversationId=reply.conversation_id)
        await ocean.port_client.report_run_completed(run, success=True, message=answer)
        logger.info(
            "Copilot Studio agent replied",
            agent_schema_name=inputs.agentSchemaName,
            conversation_id=reply.conversation_id,
        )
