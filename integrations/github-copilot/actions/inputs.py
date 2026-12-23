import re
from typing import Annotated, Any
from urllib.parse import urlsplit

from pydantic import BeforeValidator, Field
from pydantic_core import PydanticCustomError

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

DEFAULT_TIMEOUT_SECONDS = 1800
MAX_TIMEOUT_SECONDS = 6000

_GITHUB_HOSTS = {"github.com", "www.github.com"}
_GITHUB_HOST_SUFFIX = ".ghe.com"
# Both names end up in a URL path, so nothing outside GitHub's characters.
_NAME_PATTERN = re.compile(r"[A-Za-z0-9._-]+")
_SSH_PATTERN = re.compile(r"git@(?P<host>[^/:]+):(?P<path>.*)")


def _invalid(message: str) -> PydanticCustomError:
    # The message goes through the context so braces in user input are kept.
    return PydanticCustomError("invalid_input", "{reason}", {"reason": message})


def _entity_identifier(value: object) -> object:
    if isinstance(value, dict) and isinstance(value.get("identifier"), str):
        return value["identifier"]
    return value


def _blank_to_none(value: object) -> object:
    """Port sends null or an empty string for an optional input left empty."""
    if isinstance(value, str):
        return value.strip() or None
    return value


def _default_when_blank(default: object) -> BeforeValidator:
    def validate(value: object) -> object:
        value = _blank_to_none(value)
        return default if value is None else value

    return BeforeValidator(validate)


def _required_text(value: object) -> object:
    value = _blank_to_none(value)
    if value is None:
        raise _invalid("a value is required, but it is empty")
    return value


def _is_github_host(host: str) -> bool:
    return host in _GITHUB_HOSTS or host.endswith(_GITHUB_HOST_SUFFIX)


def _split_repository(value: str) -> tuple[str, list[str]]:
    """Return the host ("" when none is given) and the path segments."""
    if ssh := _SSH_PATTERN.fullmatch(value):
        host, path = ssh["host"].lower(), ssh["path"]
    else:
        segments = value.strip("/").split("/")
        first = segments[0].lower()
        has_scheme = "://" in value
        # Owners have no dots, so a dotted first part of three is a host.
        if not has_scheme and not (
            _is_github_host(first) or (len(segments) > 2 and "." in first)
        ):
            return "", segments
        url = urlsplit(value if has_scheme else f"https://{value}")
        if url.scheme not in ("http", "https"):
            raise _invalid(f"'{value}' is not an http(s) or git@ repository URL")
        host, path = url.hostname or "", url.path
    # Another host's link would start the task in a different repository.
    if not _is_github_host(host):
        raise _invalid(f"'{host}' is not a GitHub host")
    return host, path.strip("/").split("/")


def _repository(value: object) -> str:
    value = _required_text(_entity_identifier(value))
    if not isinstance(value, str):
        raise _invalid("expected a repository name, URL or Port entity")
    host, segments = _split_repository(value)
    if host:
        # A URL may continue past the repository, such as /tree/main.
        segments = segments[:2]
    if len(segments) > 2 or (host and len(segments) < 2):
        raise _invalid(f"'{value}' does not name a repository")
    segments[-1] = segments[-1].removesuffix(".git")
    for name in segments:
        if not _NAME_PATTERN.fullmatch(name) or name in (".", ".."):
            raise _invalid(f"'{value}' is not a valid repository")
    return "/".join(segments)


def _agent_name(value: object) -> object:
    value = _blank_to_none(_entity_identifier(value))
    if not isinstance(value, str):
        return value
    name = value.rsplit("/", 1)[-1]
    suffix = ".agent.md" if name.endswith(".agent.md") else ".md"
    name = name.removesuffix(suffix)
    if not name:
        raise _invalid(f"'{value}' does not name a custom agent")
    return name


OptionalStr = Annotated[str | None, BeforeValidator(_blank_to_none)]
Flag = Annotated[bool, _default_when_blank(False)]


class TriggerAgentInputs(AbstractActionInput):
    repository: Annotated[str, BeforeValidator(_repository)] = Field(
        title="Repository",
        description=(
            "The repository Copilot works in: repo, owner/repo, a GitHub URL or "
            "a repository entity. The owner, if given, must be the configured "
            "githubOrganization."
        ),
    )
    prompt: Annotated[str, BeforeValidator(_required_text)] = Field(
        title="Prompt",
        description="What you want Copilot to do",
    )
    customAgent: Annotated[str | None, BeforeValidator(_agent_name)] = Field(
        None,
        title="Custom agent",
        description=(
            "Custom agent to run the task, defined in the repository at "
            ".github/agents/<name>.agent.md. Give the name, the file name or "
            "path, or the agent's entity."
        ),
    )
    model: OptionalStr = Field(
        None,
        title="Model",
        description=(
            "Model Copilot uses. Leave empty for auto. The models GitHub "
            "allows depend on your Copilot plan and policy."
        ),
    )
    baseRef: OptionalStr = Field(
        None,
        title="Base branch",
        description=(
            "Branch that Copilot's new branch and pull request start from. Leave "
            "empty for the default branch."
        ),
    )
    createPullRequest: Flag = Field(
        False,
        title="Create pull request",
        description=(
            "Whether Copilot opens a pull request. When false, Copilot still "
            "pushes its changes to a new branch, but opens no pull request."
        ),
    )
    reportCompletion: Flag = Field(
        False,
        title="Report completion",
        description=(
            "Whether the run waits for the task and reports its result. Waiting "
            "holds an integration worker until the task ends or times out. When "
            "false, the run succeeds once the task has started."
        ),
    )
    timeoutSeconds: Annotated[float, _default_when_blank(DEFAULT_TIMEOUT_SECONDS)] = (
        Field(
            DEFAULT_TIMEOUT_SECONDS,
            ge=1,
            le=MAX_TIMEOUT_SECONDS,
            title="Timeout (seconds)",
            description=(
                "How long the run waits for the task, from 1 to 6000 seconds "
                "(default 1800). Only used when reportCompletion is true."
            ),
        )
    )

    def repository_name(self, organization: str) -> str:
        """The repository's name, once its owner (if given) is checked against ``organization``."""
        owner, _, name = self.repository.rpartition("/")
        if owner and owner.casefold() != organization.casefold():
            raise InvalidActionParametersError(
                f"repository: the owner is '{owner}', but this integration only "
                "starts tasks in the configured githubOrganization, "
                f"'{organization}'"
            )
        return name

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
