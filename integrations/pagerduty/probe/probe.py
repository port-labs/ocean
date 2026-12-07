import asyncio
from http import HTTPStatus

from httpx import HTTPStatusError, RequestError
from loguru import logger
from port_ocean.core.probe import ProbeCheckStatus, ProbeContext

from clients.pagerduty import PagerDutyClient, PagerDutyEndpointNotFoundError
from probe.permissions import PagerDutyKindPermissionVerdict, endpoint_for


class AuthenticationFailedError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PagerDutyPermissionProbe:
    """Verifies the PagerDuty token can read each selected kind.

    PagerDuty can't be asked what a token may do (account keys are account-wide,
    user tokens follow the user's role, OAuth tokens are limited by scope), so each
    permission the selected kinds declare (``probe_permissions``) is checked by
    requesting its endpoint once with ``limit=1``, none retried. Kinds sharing a
    permission share its request.

    The first request is sent alone, as the authentication check: any failure of it
    (a rejected token, a wrong API URL, a rate limit, a server error or an
    unreachable PagerDuty) fails the whole probe after one request. The rest then
    run concurrently. A 403 denies only that permission's kinds; any other failure
    (rate limit, 5xx, network) leaves them UNKNOWN.
    """

    def __init__(self, context: ProbeContext) -> None:
        self.context = context
        self.permission_verdict = PagerDutyKindPermissionVerdict()

    async def run(self) -> None:
        required = list(
            dict.fromkeys(
                permission
                for kind in self.context.available_kinds
                for permission in self.permission_verdict.kind_permissions.get(kind, ())
            )
        )
        try:
            client = PagerDutyClient.from_ocean_configuration()
        except KeyError as error:
            setting = error.args[0]
            name = {"token": "API token", "api_url": "API URL"}.get(setting, setting)
            await self.context.fail(
                f"PagerDuty {name} is not configured. "
                "Set it in the integration config."
            )
            return
        permissions: dict[str, bool] = {}
        unverified: dict[str, str] = {}

        try:
            if required:
                gate, *rest = required
                permissions[gate] = await self._authenticate(client, gate)
                outcomes = await asyncio.gather(
                    *(self._check_permission(client, p) for p in rest)
                )
                for permission, (granted, reason) in zip(rest, outcomes):
                    if granted is None:
                        unverified[permission] = reason
                    else:
                        permissions[permission] = granted
        except AuthenticationFailedError as error:
            await self.context.fail(error.message)
            return

        await self._resolve_checks(permissions, unverified)

    async def _authenticate(self, client: PagerDutyClient, permission: str) -> bool:
        """Check the first permission, whose request doubles as the authentication
        check: any failure of it is a failure of the whole probe."""
        try:
            return await self._can_read(client, permission)
        except PagerDutyEndpointNotFoundError as error:
            raise AuthenticationFailedError(
                "Could not find the PagerDuty API at the configured API URL, "
                "please ensure the API URL is correct."
            ) from error
        except HTTPStatusError as error:
            raise AuthenticationFailedError(
                "Could not verify the connection to PagerDuty. "
                "Ensure the API URL is correct and that PagerDuty is reachable."
            ) from error
        except RequestError as error:
            raise AuthenticationFailedError(
                "PagerDuty could not be reached while verifying authentication: "
                f"{error}"
            ) from error

    async def _check_permission(
        self, client: PagerDutyClient, permission: str
    ) -> tuple[bool | None, str]:
        """Return whether *permission* is held, or None and why it couldn't be
        verified. A rejected token still fails the whole probe."""
        endpoint = endpoint_for(permission)
        try:
            return await self._can_read(client, permission), ""
        except PagerDutyEndpointNotFoundError:
            # The authentication request already proved the API URL right.
            return (
                None,
                f"GET /{endpoint} was not found, so access couldn't be verified.",
            )
        except HTTPStatusError as error:
            status_code = error.response.status_code
            logger.warning(f"PagerDuty probe of {endpoint}: HTTP {status_code}")
            if status_code == HTTPStatus.TOO_MANY_REQUESTS:
                return (
                    None,
                    f"PagerDuty rate limited GET /{endpoint}, "
                    "so access couldn't be verified.",
                )
            return (
                None,
                f"GET /{endpoint} returned HTTP {status_code}, "
                "so access couldn't be verified.",
            )
        except RequestError as error:
            return (
                None,
                "PagerDuty could not be reached while checking "
                f"GET /{endpoint}: {error}",
            )

    @staticmethod
    async def _can_read(client: PagerDutyClient, permission: str) -> bool:
        """Return whether the token can list the permission's endpoint. A 404, other
        HTTP errors and network errors are left to the caller."""
        try:
            await client.check_read_access(endpoint_for(permission))
        except HTTPStatusError as error:
            if error.response.status_code == HTTPStatus.UNAUTHORIZED:
                raise AuthenticationFailedError(
                    "Failed to verify PagerDuty authentication: the API token was "
                    "rejected. Ensure the token is valid and that the API URL matches "
                    "your PagerDuty region."
                ) from error
            if error.response.status_code == HTTPStatus.FORBIDDEN:
                return False
            raise
        return True

    async def _resolve_checks(
        self, permissions: dict[str, bool], unverified: dict[str, str]
    ) -> None:
        checks = await self.context.setup_unscoped_checks()
        for check in checks:
            needed = self.permission_verdict.kind_permissions.get(check.kind, ())
            reasons = [unverified[p] for p in needed if p in unverified]
            if reasons:
                check.status = ProbeCheckStatus.UNKNOWN
                check.message = " ".join(reasons)
            else:
                check.status, check.message = self.permission_verdict.verdict(
                    check.kind, permissions
                )
        await self.context.update_progress()
