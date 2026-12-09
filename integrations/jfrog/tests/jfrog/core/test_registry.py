from jfrog.core.exporters.build import ListBuildOptions
from jfrog.core.exporters.project import ListProjectOptions
from jfrog.core.exporters.vulnerability import ListVulnerabilityOptions
from jfrog.core.registry import KIND_REGISTRY, all_live_events, resolve_spec
from jfrog.kinds import ObjectKind
from tests.helpers import resource_config


def test_every_kind_is_registered() -> None:
    assert set(KIND_REGISTRY) == set(ObjectKind)


def test_unknown_kind_has_no_spec() -> None:
    assert resolve_spec("custom") is None
    assert resolve_spec("docker-tag") is KIND_REGISTRY[ObjectKind.DOCKER_TAG]


def test_build_options_read_the_selector() -> None:
    build = resource_config("build", {"lookbackDays": 7, "enrichments": ["vcs"]})
    assert KIND_REGISTRY[ObjectKind.BUILD].build_options(build) == ListBuildOptions(
        lookback_days=7, enrichments=["vcs"]
    )
    project = resource_config("project")
    assert KIND_REGISTRY[ObjectKind.PROJECT].build_options(
        project
    ) == ListProjectOptions(enrichments=[])
    vulnerability = resource_config("vulnerability", {"severities": []})
    assert KIND_REGISTRY[ObjectKind.VULNERABILITY].build_options(
        vulnerability
    ) == ListVulnerabilityOptions(severities=[])


def test_live_events_are_collected_once_per_domain() -> None:
    assert sorted(events.key for events in all_live_events()) == [
        "artifact",
        "build",
        "docker",
        "xray-scan",
    ]
