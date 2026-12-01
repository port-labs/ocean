from types import SimpleNamespace

from port_ocean.core.integrations.mixins.sync_raw import resources_for_resync


def _resource(kind: str, system_blueprint: bool = False) -> SimpleNamespace:
    return SimpleNamespace(kind=kind, system_blueprint=system_blueprint)


def test_system_mapping_off_skips_system_blueprint_resources() -> None:
    resources = [
        _resource("repository"),
        _resource("pull-request", system_blueprint=True),
    ]

    assert resources_for_resync(resources, system_blueprint=False) == [
        (0, resources[0])
    ]


def test_system_mapping_on_keeps_every_resource() -> None:
    resources = [
        _resource("repository"),
        _resource("pull-request", system_blueprint=True),
    ]

    assert resources_for_resync(resources, system_blueprint=True) == [
        (0, resources[0]),
        (1, resources[1]),
    ]
