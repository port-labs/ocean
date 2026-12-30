from typing import Any

from pydantic import ConfigDict, Field

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.exceptions.execution_manager import InvalidActionParametersError


class TriggerAgentInputs(AbstractActionInput):
    model_config = ConfigDict(str_strip_whitespace=True)

    # "repo" or "owner/repo". It ends up in a URL path, hence the pattern.
    repository: str = Field(pattern=r"^([A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+$")
    prompt: str = Field(min_length=1)
    customAgent: str | None = None
    model: str | None = None
    baseRef: str | None = None
    createPullRequest: bool = False
    reportCompletion: bool = False

    def owner_and_name(self, default_owner: str | None) -> tuple[str, str]:
        owner, _, name = self.repository.rpartition("/")
        owner = owner or default_owner or ""
        if not owner:
            raise InvalidActionParametersError(
                f"repository: '{name}' has no owner, and githubOrganization isn't "
                "set. Give it as owner/repo."
            )
        return owner, name

    def to_request_body(self) -> dict[str, Any]:
        """The body of ``POST /agents/repos/{owner}/{repo}/tasks``."""
        body: dict[str, Any] = {
            "prompt": self.prompt,
            "create_pull_request": self.createPullRequest,
        }
        optional = {
            "model": self.model,
            "custom_agent": self.customAgent,
            "base_ref": self.baseRef,
        }
        body.update({key: value for key, value in optional.items() if value})
        return body
