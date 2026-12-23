from collections.abc import Mapping

from port_ocean.core.handlers.port_app_config.validators import (
    get_kind_probe_permissions,
)
from port_ocean.core.probe import KindPermissionVerdict, PermissionCombination

from integration import PagerdutyPortAppConfig

PERMISSION_SUFFIX = ".read"


def endpoint_for(permission: str) -> str:
    """The list endpoint that checks *permission*. PagerDuty can't be asked what a
    token may do, so each declared permission (a scoped OAuth scope, named
    ``<resource>.read``) is checked by listing ``/<resource>``, the endpoint the
    exporter reads. Every scope's reference page states it this way:
    https://docs.pagerduty.com/developer/api/reference/rest"""
    return permission.removesuffix(PERMISSION_SUFFIX)


class PagerDutyKindPermissionVerdict(KindPermissionVerdict):
    def load_kind_permissions(self) -> Mapping[str, tuple[str, ...]]:
        return get_kind_probe_permissions(PagerdutyPortAppConfig)

    @property
    def combination(self) -> PermissionCombination:
        return PermissionCombination.AND

    def granted_message(self, granted: tuple[str, ...]) -> str:
        return "PagerDuty access verified: " + ", ".join(granted)
