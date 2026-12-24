from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from github.core.exporters.ci_agent_exporter.constants import (
    AgentRole,
    COPILOT_SETUP_STEPS_JOB,
    Detection,
)


class CopilotSetupSteps(BaseModel):
    """Runner and timeout from the ``copilot-setup-steps`` job (GitHub Actions YAML)."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    runs_on: Any = Field(default=None, alias="runs-on")
    timeout_minutes: Any = Field(default=None, alias="timeout-minutes")

    @classmethod
    def from_workflow_yaml(cls, document: Any) -> CopilotSetupSteps:
        """Parse the ``copilot-setup-steps`` job from a workflow document."""
        if not isinstance(document, dict):
            return cls()
        jobs = document.get("jobs")
        if not isinstance(jobs, dict):
            return cls()
        job = jobs.get(COPILOT_SETUP_STEPS_JOB)
        if not isinstance(job, dict):
            return cls()
        return cls.model_validate(job)


class WorkflowDetails(BaseModel):
    """What a workflow file says about every agent it runs."""

    name: str
    path: str
    triggers: list[str] = Field(default_factory=list)
    dispatch_inputs: list[str] = Field(default_factory=list)
    repository_dispatch_types: list[str] = Field(default_factory=list)


class AgentDetails(BaseModel):
    """What one detection signal learned about the agent itself.

    Only the fields a signal sets are copied onto ``CiAgent``.
    """

    mode: str | None = None
    action: str | None = None
    version: str | None = None
    model: str | None = None
    prompt: str | None = None
    allowed_tools: list[str] = Field(default_factory=list)
    mcp_config: list[str] = Field(default_factory=list)
    declared_skills: list[str] = Field(default_factory=list)
    declared_plugins: list[str] = Field(default_factory=list)
    declared_mcp_servers: list[str] = Field(default_factory=list)
    engine: str | None = None
    entrypoint: str | None = None
    source_path: str | None = None
    safe_outputs: list[str] = Field(default_factory=list)


class CiAgent(BaseModel):
    """Normalized CI agent parsed out of a workflow file or Copilot agent profile."""

    identifier: str
    name: str
    path: str
    job: str | None = None
    job_display_name: str | None = None
    provider: str
    vendor: str
    role: AgentRole = "agent"
    detection: Detection = "confirmed"
    mode: str | None = None
    action: str | None = None
    version: str | None = None
    triggers: list[str] = Field(default_factory=list)
    runs_on: Any = None
    permissions: Any = None
    timeout_minutes: Any = None
    model: str | None = None
    prompt: str | None = None
    allowed_tools: list[str] = Field(default_factory=list)
    mcp_config: list[str] = Field(default_factory=list)
    declared_skills: list[str] = Field(default_factory=list)
    declared_plugins: list[str] = Field(default_factory=list)
    declared_mcp_servers: list[str] = Field(default_factory=list)
    secret_names: list[str] = Field(default_factory=list)
    base_url_env_keys: list[str] = Field(default_factory=list)
    cloud_provider: str | None = None
    engine: str | None = None
    entrypoint: str | None = None
    source_path: str | None = None
    safe_outputs: list[str] = Field(default_factory=list)
    dispatch_inputs: list[str] = Field(default_factory=list)
    repository_dispatch_types: list[str] = Field(default_factory=list)
    blob_sha: str | None = None


class CiAgentRawItem(BaseModel):
    """Raw item emitted for the `ci-agent` kind."""

    ci_agent: CiAgent
    repository: dict[str, Any] = Field(serialization_alias="__repository")
    branch: str = Field(serialization_alias="__branch")
    organization: str | None = Field(default=None, serialization_alias="__organization")

    @classmethod
    def build(
        cls,
        *,
        agent: CiAgent,
        repository: dict[str, Any],
        branch: str,
        organization: str | None = None,
    ) -> dict[str, Any]:
        """Single entry point for building a ci-agent raw item."""
        return cls(
            ci_agent=agent,
            repository=repository,
            branch=branch,
            organization=organization,
        ).model_dump(by_alias=True)
