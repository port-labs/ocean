from typing import Literal

from pydantic.v1 import Field


from port_ocean.core.handlers import APIPortAppConfig
from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
)
from port_ocean.core.integrations.base import BaseIntegration

from actions.trigger_agent_executor import TriggerAgentExecutor
from kinds import ObjectKind


class OrganizationUsageMetricsResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.ORGANIZATION_USAGE_METRICS] = Field(
        title="GitHub Copilot Organization Usage Metrics",
        description="GitHub Copilot organization usage metrics resource kind.",
    )


class UserUsageMetricsResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.USER_USAGE_METRICS] = Field(
        title="GitHub Copilot User Usage Metrics",
        description="GitHub Copilot user usage metrics resource kind.",
    )


class OrganizationUserUsageMetricsResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.ORGANIZATION_USER_USAGE_METRICS] = Field(
        title="GitHub Copilot Organization User Usage Metrics",
        description="GitHub Copilot organization user usage metrics resource kind.",
    )


class EnterpriseUsageMetricsResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.ENTERPRISE_USAGE_METRICS] = Field(
        title="GitHub Copilot Enterprise Usage Metrics",
        description="GitHub Copilot enterprise usage metrics resource kind.",
    )


class EnterpriseUserUsageMetricsResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.ENTERPRISE_USER_USAGE_METRICS] = Field(
        title="GitHub Copilot Enterprise User Usage Metrics",
        description="GitHub Copilot enterprise user usage metrics resource kind.",
    )


class CopilotAgentTaskResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.COPILOT_AGENT_TASK] = Field(
        title="GitHub Copilot Agent Task",
        description=(
            "Copilot cloud agent tasks, listed per repository. "
            "Requires a fine-grained PAT with the 'Agent tasks: Read' permission."
        ),
    )


class CopilotAgentSessionResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.COPILOT_AGENT_SESSION] = Field(
        title="GitHub Copilot Agent Session",
        description=(
            "Sessions (runs) of Copilot cloud agent tasks. "
            "Requires a fine-grained PAT with the 'Agent tasks: Read' permission."
        ),
    )


class GithubCopilotPortAppConfig(PortAppConfig):
    resources: list[
        OrganizationUsageMetricsResourceConfig
        | UserUsageMetricsResourceConfig
        | OrganizationUserUsageMetricsResourceConfig
        | EnterpriseUsageMetricsResourceConfig
        | EnterpriseUserUsageMetricsResourceConfig
        | CopilotAgentTaskResourceConfig
        | CopilotAgentSessionResourceConfig
    ] = Field(
        default_factory=list,
    )  # type: ignore[assignment]


class GithubCopilotIntegration(BaseIntegration):
    action_executors = [TriggerAgentExecutor]

    class AppConfigHandlerClass(APIPortAppConfig):
        CONFIG_CLASS = GithubCopilotPortAppConfig
