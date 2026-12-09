from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from jfrog.clients.client_factory import ClientType
from jfrog.config.resources import (
    JFrogArtifactResourceConfig,
    JFrogBuildResourceConfig,
    JFrogDockerTagResourceConfig,
    JFrogProjectResourceConfig,
    JFrogVulnerabilityResourceConfig,
)
from jfrog.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from jfrog.core.exporters.artifact import ArtifactExporter, ListArtifactOptions
from jfrog.core.exporters.artifact.live_events import ARTIFACT_LIVE_EVENTS
from jfrog.core.exporters.build import BuildExporter, ListBuildOptions
from jfrog.core.exporters.build.live_events import BUILD_LIVE_EVENTS
from jfrog.core.exporters.docker_tag import DockerTagExporter, ListDockerTagOptions
from jfrog.core.exporters.docker_tag.live_events import (
    DOCKER_LIVE_EVENTS,
    XRAY_SCAN_LIVE_EVENTS,
)
from jfrog.core.exporters.project import ListProjectOptions, ProjectExporter
from jfrog.core.exporters.repository import ListRepositoryOptions, RepositoryExporter
from jfrog.core.exporters.vulnerability import (
    ListVulnerabilityOptions,
    VulnerabilityExporter,
)
from jfrog.core.live_events import LiveEvents
from jfrog.kinds import ObjectKind


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    # Resource config -> List<Kind>Options. The only place selectors are read.
    build_options: Callable[[Any], BaseOptions]
    client_type: ClientType = ClientType.HTTP
    incremental: bool = False
    enabled_when: Callable[[], bool] | None = None
    live_events: tuple[LiveEvents, ...] = ()


def _project_options(config: JFrogProjectResourceConfig) -> ListProjectOptions:
    return ListProjectOptions(enrichments=list(config.selector.enrichments))


def _build_options(config: JFrogBuildResourceConfig) -> ListBuildOptions:
    return ListBuildOptions(
        lookback_days=config.selector.lookback_days,
        enrichments=list(config.selector.enrichments),
    )


def _docker_tag_options(config: JFrogDockerTagResourceConfig) -> ListDockerTagOptions:
    return ListDockerTagOptions(
        include_remote_cache=config.selector.include_remote_cache,
        repositories=config.selector.repositories,
    )


def _artifact_options(config: JFrogArtifactResourceConfig) -> ListArtifactOptions:
    return ListArtifactOptions(
        modified_since_days=config.selector.modified_since_days,
        repositories=config.selector.repositories,
    )


def _vulnerability_options(
    config: JFrogVulnerabilityResourceConfig,
) -> ListVulnerabilityOptions:
    return ListVulnerabilityOptions(
        severities=list(config.selector.severities),
        repositories=config.selector.repositories,
    )


KIND_REGISTRY: dict[ObjectKind, KindSpec] = {
    ObjectKind.PROJECT: KindSpec(
        exporter=ProjectExporter, build_options=_project_options
    ),
    ObjectKind.REPOSITORY: KindSpec(
        exporter=RepositoryExporter,
        build_options=lambda config: ListRepositoryOptions(),
    ),
    ObjectKind.BUILD: KindSpec(
        exporter=BuildExporter,
        build_options=_build_options,
        live_events=(BUILD_LIVE_EVENTS,),
    ),
    ObjectKind.DOCKER_TAG: KindSpec(
        exporter=DockerTagExporter,
        build_options=_docker_tag_options,
        live_events=(DOCKER_LIVE_EVENTS, XRAY_SCAN_LIVE_EVENTS),
    ),
    ObjectKind.ARTIFACT: KindSpec(
        exporter=ArtifactExporter,
        build_options=_artifact_options,
        live_events=(ARTIFACT_LIVE_EVENTS,),
    ),
    ObjectKind.VULNERABILITY: KindSpec(
        exporter=VulnerabilityExporter,
        build_options=_vulnerability_options,
        live_events=(XRAY_SCAN_LIVE_EVENTS,),
    ),
}

# JFrog has no user-defined kinds.
FALLBACK_SPEC: KindSpec | None = None


def resolve_spec(kind: str) -> KindSpec | None:
    return KIND_REGISTRY.get(kind) or FALLBACK_SPEC  # type: ignore[call-overload]


def all_live_events() -> list[LiveEvents]:
    """Every event domain a kind listens to, once each."""
    unique: dict[str, LiveEvents] = {}
    for spec in KIND_REGISTRY.values():
        for live_events in spec.live_events:
            unique.setdefault(live_events.key, live_events)
    return list(unique.values())
