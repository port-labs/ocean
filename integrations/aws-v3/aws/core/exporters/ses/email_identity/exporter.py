from typing import Any
from collections.abc import AsyncGenerator
from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.ses.email_identity.actions import (
    EmailIdentityRecord,
    SesEmailIdentityActionsMap,
)
from aws.core.exporters.ses.email_identity.models import EmailIdentity
from aws.core.exporters.ses.email_identity.models import (
    SingleEmailIdentityRequest,
    PaginatedEmailIdentityRequest,
)
from aws.core.exporters.ses.regions import SES_SUPPORTED_REGIONS
from aws.core.helpers.types import SupportedServices
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector


class SesEmailIdentityExporter(IResourceExporter[list[EmailIdentityRecord]]):
    _service_name: SupportedServices = "sesv2"
    _model_cls: type[EmailIdentity] = EmailIdentity
    _actions_map: type[SesEmailIdentityActionsMap] = SesEmailIdentityActionsMap
    _supported_regions: frozenset[str] = SES_SUPPORTED_REGIONS

    async def get_resource(self, options: SingleEmailIdentityRequest) -> dict[str, Any]:
        """Fetch detailed attributes of a single SES email identity."""
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            # Live-event single-identity fetch only has an identity name from CloudTrail.
            # GetEmailIdentityAction swallows recoverable not-found errors,
            # so the inspector would return an empty stub for a deleted identity.
            # Confirm it exists so a missing identity raises and the live-event handler
            # can treat the update as a delete instead.
            await proxy.client.get_email_identity(  # type: ignore[attr-defined]
                EmailIdentity=options.identity_name
            )

            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            result = await inspector.inspect(
                [EmailIdentityRecord(IdentityName=options.identity_name)],
                options.include,
                extra_context={
                    "AccountId": options.account_id,
                    "Region": options.region,
                },
            )
            return result[0] if result else {}

    async def get_paginated_resources(
        self, options: PaginatedEmailIdentityRequest
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Fetch all SES email identities in a region."""
        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )

            next_token: str | None = None
            while True:
                kwargs: dict[str, Any] = {"NextToken": next_token} if next_token else {}
                response = await proxy.client.list_email_identities(  # type: ignore[attr-defined]
                    **kwargs
                )
                identities = response.get("EmailIdentities", [])
                if identities:
                    action_result = await inspector.inspect(
                        identities,
                        options.include,
                        extra_context={
                            "AccountId": options.account_id,
                            "Region": options.region,
                        },
                    )
                    yield action_result
                else:
                    yield []

                next_token = response.get("NextToken")
                if not next_token:
                    break
