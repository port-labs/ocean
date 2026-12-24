from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class LiveEvents:
    """A JFrog Event Service domain a kind listens to. Each becomes one
    webhook subscription (JFrog allows one domain per subscription)."""

    key: str  # subscription key suffix
    domain: str
    event_types: tuple[str, ...]
    criteria: dict[str, Any] = field(default_factory=dict)
    # Whether a Project Admin can subscribe to it within a project.
    project_scoped: bool = True


# Local and federated repositories: the ones the integration syncs.
REPOSITORY_CRITERIA: dict[str, Any] = {
    "anyLocal": True,
    "anyRemote": False,
    "anyFederated": True,
    "repoKeys": [],
    "includePatterns": [],
    "excludePatterns": [],
}
