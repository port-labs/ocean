from types import SimpleNamespace

from port_ocean.core.integrations.mixins.sync_raw import (
    resources_for_resync,
    system_blueprint_requested,
)


def _resource(kind: str, system_blueprint: bool = False) -> SimpleNamespace:
    return SimpleNamespace(kind=kind, system_blueprint=system_blueprint)


def test_customer_resync_skips_system_blueprint_resources() -> None:
    resources = [
        _resource("repository"),
        _resource("pull-request", system_blueprint=True),
    ]

    assert system_blueprint_requested({}) is False
    assert system_blueprint_requested(None) is False
    assert system_blueprint_requested({"system_blueprint": False}) is False
    assert resources_for_resync(resources, system_blueprint=False) == [
        (0, resources[0])
    ]


def test_system_blueprint_resync_keeps_every_resource() -> None:
    resources = [
        _resource("repository"),
        _resource("pull-request", system_blueprint=True),
    ]

    assert system_blueprint_requested({"systemBlueprint": True}) is True
    assert resources_for_resync(resources, system_blueprint=True) == [
        (0, resources[0]),
        (1, resources[1]),
    ]
