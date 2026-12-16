from collections import defaultdict
from typing import Any
from collections.abc import Iterator

from httpx import HTTPStatusError
from loguru import logger
from pydantic.v1 import ValidationError

from datadog.client import DatadogClient
from datadog.core.exporters import OrgExporter
from datadog.types import DatadogCredentialMap, OrgCredentials
from port_ocean.context.ocean import ocean

from datadog.exceptions import IntegrationMissingConfigError


def get_credential_map(config: dict[str, Any]) -> list[OrgCredentials]:
    credential_map_string = config.get("datadog_credential_map")
    if not credential_map_string:
        raise IntegrationMissingConfigError(
            "datadogCredentialMap (JSON string) must be provided for multi-org setups"
        )
    try:
        return DatadogCredentialMap.parse_raw(credential_map_string).__root__
    except ValidationError as e:
        logger.error(f"Failed to parse datadogCredentialMap: {e}")
        raise IntegrationMissingConfigError(f"Invalid datadogCredentialMap: {e}") from e


def init_client_single_org(config: dict[str, Any]) -> DatadogClient:
    return DatadogClient(
        config["datadog_base_url"],
        config["datadog_api_key"],
        config["datadog_application_key"],
        config["datadog_access_token"],
    )


def init_client_for_multi_org(config: dict[str, Any]) -> Iterator[DatadogClient]:
    for credentials in get_credential_map(config):
        yield DatadogClient(
            credentials.base_url or config["datadog_base_url"],
            credentials.api_key,
            credentials.app_key,
            org_id=credentials.org_id,
            org_name=credentials.org_name,
        )


class DatadogClientManager:
    """Owns the set of Datadog clients for the integration.

    For multi-org installs each client's org identity is resolved once at startup
    (``validate_credentials``): taken from the credential map when supplied, or
    fetched from Datadog otherwise. Clients whose identity can't be resolved are
    dropped. Live events are then routed to candidate clients by org_id (audit
    trail) or org_name (monitor webhooks).
    """

    def __init__(self, config: dict[str, Any]) -> None:
        self.is_multi_org: bool = bool(config.get("datadog_credential_map"))
        self._clients: list[DatadogClient] = (
            list(init_client_for_multi_org(config))
            if self.is_multi_org
            else [init_client_single_org(config)]
        )
        self._clients_by_org_id: dict[str, DatadogClient] = {}
        self._clients_by_org_name: dict[str, list[DatadogClient]] = {}

    @property
    def clients(self) -> list[DatadogClient]:
        return self._clients

    async def validate_credentials(self) -> None:
        """Resolve each client's org identity (public id + name) for multi-org installs.

        Identity supplied in the credential map is used as-is; it is fetched from
        Datadog only when not supplied. A client whose identity is neither supplied
        nor resolvable is dropped, so resyncs and live events only run against
        routable clients. No-op for single-org installs, which keep their sole client.
        """
        if not self.is_multi_org:
            return

        valid: list[DatadogClient] = []
        for client in self._clients:
            if not (client.org_id and client.org_name):
                org = await self._fetch_org(client)
                if org is None:
                    logger.warning(
                        f"Dropping Datadog credentials for base url '{client.api_url}': "
                        "org identity was not supplied and could not be resolved",
                        application_key_prefix=client.dd_app_key[:5],
                    )
                    continue
                client.org_id, client.org_name = org
            valid.append(client)
            logger.info(
                f"Resolved Datadog org '{client.org_name}' (id={client.org_id})"
            )

        self._clients = valid
        self._build_indexes()

    @staticmethod
    async def _fetch_org(client: DatadogClient) -> tuple[str, str] | None:
        """Return ``(org_id, org_name)`` for *client* by querying Datadog, or None
        when the keys are rejected or no org is returned."""
        try:
            async for orgs in OrgExporter(client).get_paginated_resources():
                for org in orgs:
                    public_id, name = org.get("public_id"), org.get("name")
                    if public_id and name:
                        return public_id, name
        except HTTPStatusError as e:
            logger.warning(
                f"Datadog rejected credentials for '{client.api_url}' "
                f"({e.response.status_code})"
            )
        return None

    def _build_indexes(self) -> None:
        by_id: dict[str, DatadogClient] = {}
        by_name: dict[str, list[DatadogClient]] = defaultdict(list)
        for client in self._clients:
            org_id, org_name = client.org_id, client.org_name
            if org_id is None or org_name is None:
                continue
            by_id[org_id] = client
            by_name[self._normalize_org_name(org_name)].append(client)
        self._clients_by_org_id = by_id
        self._clients_by_org_name = by_name

    @staticmethod
    def _normalize_org_name(org_name: str) -> str:
        return org_name.lower()

    def get_client_by_org_id(self, org_id: str) -> DatadogClient | None:
        """Return the client for the org with *org_id* (audit-trail routing), or None.

        Datadog public ids are unique, so at most one client matches. Single-org
        installs always use their sole client.
        """
        if not self.is_multi_org:
            return self._clients[0]
        client = self._clients_by_org_id.get(org_id)
        if client is None:
            logger.warning(
                f"No client found for org id '{org_id}'. The credential for this "
                f"org may not be configured or was deemed invalid during setup."
            )
        return client

    def get_clients_by_org_name(self, org_name: str | None) -> list[DatadogClient]:
        """Return candidate clients for the org named *org_name* (monitor routing).

        Single-org installs always use their sole client. Datadog org names are
        case-insensitive and several orgs may share a name, so multi-org installs
        may return multiple candidates; the caller tries each in turn.
        """
        if not self.is_multi_org:
            return self._clients
        if org_name is None:
            return []
        clients = self._clients_by_org_name.get(self._normalize_org_name(org_name), [])
        if not clients:
            logger.warning(
                f"No client found for org name '{org_name}'. The credential for this "
                f"org may not be configured or was deemed invalid during setup."
            )
        return clients


_client_manager: DatadogClientManager | None = None


def get_client_manager() -> DatadogClientManager:
    """Return the process-wide client manager, building it on first use."""
    global _client_manager
    if _client_manager is None:
        _client_manager = DatadogClientManager(ocean.integration_config)
    return _client_manager
