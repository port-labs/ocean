from jfrog.core.exporters.artifact import ListArtifactOptions
from jfrog.core.exporters.project import ListProjectOptions
from jfrog.core.registry import KIND_REGISTRY, all_live_events, resolve_spec
from jfrog.kinds import ObjectKind
from tests.helpers import resource_config


def test_every_kind_is_registered() -> None:
    assert set(KIND_REGISTRY) == set(ObjectKind)


def test_unknown_kind_has_no_spec() -> None:
    assert resolve_spec("custom") is None
    assert resolve_spec("artifact") is KIND_REGISTRY[ObjectKind.ARTIFACT]


def test_build_options_read_the_selector() -> None:
    artifact = resource_config(
        "artifact", {"modifiedSinceDays": 7, "repositories": ["libs-local"]}
    )
    assert KIND_REGISTRY[ObjectKind.ARTIFACT].build_options(
        artifact
    ) == ListArtifactOptions(modified_since_days=7, repositories=["libs-local"])
    project = resource_config("project", {"enrichments": ["members"]})
    assert KIND_REGISTRY[ObjectKind.PROJECT].build_options(
        project
    ) == ListProjectOptions(enrichments=["members"])


def test_live_events_are_collected_once_per_domain() -> None:
    assert [events.key for events in all_live_events()] == ["artifact"]
