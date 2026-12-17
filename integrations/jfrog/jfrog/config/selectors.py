from typing import Literal

from port_ocean.core.handlers.port_app_config.models import Selector
from pydantic.v1 import Field

Severity = Literal["Critical", "High", "Medium", "Low", "Unknown"]


class JFrogProjectSelector(Selector):
    enrichments: list[Literal["members"]] = Field(
        default_factory=list,
        title="Enrichments",
        description=(
            "Optional enrichments. `members` adds each project's users and groups "
            "with their roles, at two extra API calls per project."
        ),
    )


class JFrogBuildSelector(Selector):
    lookback_days: int = Field(
        default=90,
        alias="lookbackDays",
        ge=1,
        le=3650,
        title="Lookback days",
        description="Sync builds with a run started in the last N days. Default is 90.",
    )
    enrichments: list[Literal["vcs"]] = Field(
        default_factory=list,
        title="Enrichments",
        description=(
            "Optional enrichments. `vcs` reads the build-info of each build's latest "
            "run for its VCS revision, branch and message, at one extra API call per build."
        ),
    )


class JFrogDockerTagSelector(Selector):
    include_remote_cache: bool = Field(
        default=False,
        alias="includeRemoteCache",
        title="Include remote cache",
        description="Also sync tags cached from remote registries such as Docker Hub.",
    )
    repositories: list[str] | None = Field(
        default=None,
        title="Repositories",
        description="Only sync tags from these Docker repositories. Default: all of them.",
    )


class JFrogArtifactSelector(Selector):
    modified_since_days: int = Field(
        default=30,
        alias="modifiedSinceDays",
        ge=1,
        le=3650,
        title="Modified since days",
        description="Sync files deployed or modified in the last N days. Default is 30.",
    )
    repositories: list[str] | None = Field(
        default=None,
        title="Repositories",
        description=(
            "Only sync files from these repositories. Default: every local and "
            "federated repository except Docker ones, which the docker-tag kind covers."
        ),
    )


class JFrogVulnerabilitySelector(Selector):
    severities: list[Severity] = Field(
        default=["Critical", "High"],
        title="Severities",
        description=(
            "Only sync vulnerabilities of these severities. Leave this empty to "
            "sync every severity. Adding Medium and Low multiplies the number of entities."
        ),
    )
    repositories: list[str] | None = Field(
        default=None,
        title="Repositories",
        description="Docker repositories to read. Default: every local and federated Docker repository.",
    )
