from collections.abc import Mapping
from http import HTTPStatus

from port_ocean.core.handlers.port_app_config.validators import (
    get_kind_probe_permissions,
)
from port_ocean.core.probe import KindPermissionVerdict, PermissionCombination

from integration import ServiceNowPortAppConfig

AUTHENTICATION_FAILURE = (
    "Failed to verify ServiceNow authentication. "
    "Ensure the instance URL and credentials are valid."
)


def authentication_failure_message(status_code: int | None = None) -> str:
    if status_code is None or status_code in (
        HTTPStatus.UNAUTHORIZED,
        HTTPStatus.FORBIDDEN,
    ):
        return AUTHENTICATION_FAILURE
    if status_code == HTTPStatus.NOT_FOUND:
        return (
            "Could not find the ServiceNow instance at the configured URL, "
            "please ensure the instance URL is correct."
        )
    return (
        "Could not verify the connection to ServiceNow. "
        "Ensure the instance URL is correct and that ServiceNow is reachable."
    )


class ServiceNowKindPermissionVerdict(KindPermissionVerdict):
    """A kind's permissions are the tables the credentials must be able to read."""

    def load_kind_permissions(self) -> Mapping[str, tuple[str, ...]]:
        return get_kind_probe_permissions(ServiceNowPortAppConfig)

    @property
    def combination(self) -> PermissionCombination:
        return PermissionCombination.AND

    def granted_message(self, granted: tuple[str, ...]) -> str:
        return "ServiceNow access verified: " + ", ".join(granted)
