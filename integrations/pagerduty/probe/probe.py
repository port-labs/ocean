import asyncio
from http import HTTPStatus

from httpx import HTTPStatusError, RequestError
from loguru import logger
from port_ocean.core.probe import ProbeCheckStatus, ProbeContext

from clients.pagerduty import PagerDutyClient, PagerDutyEndpointNotFoundError
from probe.permissions import (
    PagerDutyKindPermissionVerdict,
    api_url_not_found_message,
    authentication_failure_message,
    authentication_unreachable_message,
    connection_unverified_message,
    endpoint_for,
    endpoint_not_found_message,
    missing_configuration_message,
    unexpected_status_message,
    unreachable_message,
)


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
            await self.context.fail(missing_configuration_message(error.args[0]))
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
            raise AuthenticationFailedError(api_url_not_found_message()) from error
        except HTTPStatusError as error:
            raise AuthenticationFailedError(connection_unverified_message()) from error
        except RequestError as error:
            raise AuthenticationFailedError(
                authentication_unreachable_message(error)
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
            return None, endpoint_not_found_message(endpoint)
        except HTTPStatusError as error:
            status_code = error.response.status_code
            logger.warning(f"PagerDuty probe of {endpoint}: HTTP {status_code}")
            return None, unexpected_status_message(endpoint, status_code)
        except RequestError as error:
            return None, unreachable_message(endpoint, error)

    @staticmethod
    async def _can_read(client: PagerDutyClient, permission: str) -> bool:
        """Return whether the token can list the permission's endpoint. A 404, other
        HTTP errors and network errors are left to the caller."""
        try:
            await client.check_read_access(endpoint_for(permission))
        except HTTPStatusError as error:
            if error.response.status_code == HTTPStatus.UNAUTHORIZED:
                raise AuthenticationFailedError(
                    authentication_failure_message()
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
