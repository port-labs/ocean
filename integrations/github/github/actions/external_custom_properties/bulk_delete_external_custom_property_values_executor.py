from functools import partial

from loguru import logger

from github.actions.external_custom_properties.abstract_executor import (
    AbstractExternalCustomPropertiesExecutor,
)
from github.actions.external_custom_properties.utils import (
    MAX_CONCURRENT_BULK_REQUESTS,
    BulkOperationOutcome,
    external_custom_properties_action_error_message,
    external_property_values_endpoint,
    get_external_custom_properties_partition_key,
    report_bulk_operation_results,
)
from github.clients.http.base_client import AbstractGithubClient
from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from port_ocean.exceptions.identity_propagation import UserAuthRequiredError
from port_ocean.core.models import IntegrationRun
from port_ocean.utils.async_iterators import throttle_batch_operation


class BulkDeleteExternalCustomPropertyValuesExecutor(
    AbstractExternalCustomPropertiesExecutor
):
    """DELETE all values for one external custom property across organizations."""

    ACTION_NAME = "bulk_delete_external_custom_property_values"
    WEBHOOK_PROCESSOR_CLASS = None

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        return get_external_custom_properties_partition_key(run)

    async def _get_execution_clients(
        self, run: IntegrationRun
    ) -> list[AbstractGithubClient]:
        organizations: list[str] = run.execution_properties.get("orgs") or []
        return [
            await self._rest_client_for_org(run, organization)
            for organization in organizations
        ]

    async def _delete_for_organization(
        self,
        run: IntegrationRun,
        organization: str,
        property_name: str,
    ) -> BulkOperationOutcome:
        rest_client = await self._rest_client_for_org(run, organization)
        endpoint = external_property_values_endpoint(
            rest_client.base_url, organization, property_name
        )

        try:
            await rest_client.make_request(
                endpoint,
                method="DELETE",
                ignore_default_errors=False,
            )
        except UserAuthRequiredError:
            raise
        except Exception as error:
            return BulkOperationOutcome(
                target=organization,
                success=False,
                error_message=external_custom_properties_action_error_message(error),
            )

        return BulkOperationOutcome(target=organization, success=True)

    async def execute(self, run: IntegrationRun) -> None:
        property_name = run.execution_properties.get("propertyName")
        if not property_name:
            raise InvalidActionParametersError("propertyName is required")

        organizations: list[str] | None = run.execution_properties.get("orgs")
        if not organizations:
            raise InvalidActionParametersError("orgs is required")

        with logger.contextualize(property_name=property_name):
            logger.info("Processing bulk external custom property delete")
            outcomes = await throttle_batch_operation(
                [
                    partial(
                        self._delete_for_organization,
                        run,
                        organization,
                        str(property_name),
                    )
                    for organization in organizations
                ],
                MAX_CONCURRENT_BULK_REQUESTS,
            )
            await report_bulk_operation_results(
                run,
                outcomes,
                failure_log_event="Bulk external custom property delete failed",
                completion_message=lambda summary: (
                    f"Deleted external custom property '{property_name}': "
                    f"{summary.succeeded_item_count} organizations succeeded, "
                    f"{summary.failed_item_count} failed."
                ),
            )
