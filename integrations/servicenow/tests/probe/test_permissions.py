from port_ocean.core.handlers.port_app_config.validators import (
    get_kind_probe_permissions,
    get_port_app_config_kinds,
)

from integration import (
    ObjectKind,
    ServiceNowPortAppConfig,
)


def test_each_kind_maps_to_its_table_read() -> None:
    permissions = get_kind_probe_permissions(ServiceNowPortAppConfig)

    assert permissions == {
        ObjectKind.INCIDENT: (ObjectKind.INCIDENT,),
        ObjectKind.USER_GROUP: (ObjectKind.USER_GROUP,),
        ObjectKind.SERVICE_CATALOG: (ObjectKind.SERVICE_CATALOG,),
        ObjectKind.VULNERABILITY: (ObjectKind.VULNERABILITY,),
        ObjectKind.RELEASE_PROJECT: (ObjectKind.RELEASE_PROJECT,),
    }
    assert set(get_port_app_config_kinds(ServiceNowPortAppConfig)) == set(permissions)
