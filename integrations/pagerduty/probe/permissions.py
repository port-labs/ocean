from collections.abc import Mapping
from http import HTTPStatus

from port_ocean.core.handlers.port_app_config.validators import (
    get_kind_probe_permissions,
)
from port_ocean.core.probe import KindPermissionVerdict, PermissionCombination

from integration import PagerdutyPortAppConfig

# PagerDuty can't be asked what a token may do, so each permission (a scoped OAuth
# scope, as the resource configs declare it) is checked by listing the endpoint the
# exporter reads for it.
PERMISSION_ENDPOINTS: dict[str, str] = {
    "services.read": "services",
    "incidents.read": "incidents",
    "schedules.read": "schedules",
    "oncalls.read": "oncalls",
    "escalation_policies.read": "escalation_policies",
}


def authentication_failure_message() -> str:
    return (
        "Failed to verify PagerDuty authentication. Ensure the token is valid "
        "and the API URL matches your PagerDuty region "
    )


def api_url_not_found_message() -> str:
    return (
        "Could not find the PagerDuty API at the configured API URL, "
        "please ensure the API URL is correct."
    )


def unexpected_status_message(endpoint: str, status_code: int) -> str:
    if status_code == HTTPStatus.TOO_MANY_REQUESTS:
        return (
            f"PagerDuty rate limited GET /{endpoint}, so access couldn't be verified."
        )
    return (
        f"GET /{endpoint} returned HTTP {status_code}, so access couldn't be verified."
    )


def unreachable_message(endpoint: str, error: Exception) -> str:
    return f"PagerDuty could not be reached while checking GET /{endpoint}: {error}"


def authentication_unreachable_message(error: Exception) -> str:
    return f"PagerDuty could not be reached while verifying authentication: {error}"


def connection_unverified_message() -> str:
    return (
        "Could not verify the connection to PagerDuty. "
        "Ensure the API URL is correct and that PagerDuty is reachable."
    )


class PagerDutyKindPermissionVerdict(KindPermissionVerdict):
    def load_kind_permissions(self) -> Mapping[str, tuple[str, ...]]:
        return get_kind_probe_permissions(PagerdutyPortAppConfig)

    @property
    def combination(self) -> PermissionCombination:
        return PermissionCombination.AND

    def granted_message(self, granted: tuple[str, ...]) -> str:
        return "PagerDuty access verified: " + ", ".join(granted)
