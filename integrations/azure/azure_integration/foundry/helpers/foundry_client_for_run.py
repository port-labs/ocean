from __future__ import annotations

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from port_ocean.core.models import IntegrationRun

from azure_integration.foundry.clients.http.foundry_client import (
    FoundryHttpClient,
    create_foundry_client,
)


async def resolve_user_token_for_run(run: IntegrationRun) -> str | None:
    from port_ocean.identity_propagation.token_exchanger import resolve_user_token

    return await resolve_user_token(run)


async def create_ephemeral_foundry_client_for_run(
    run: IntegrationRun,
) -> FoundryHttpClient | None:
    user_token = await resolve_user_token_for_run(run)
    if not user_token:
        return None
    return FoundryHttpClient(access_token=user_token)


@asynccontextmanager
async def foundry_client_for_run(
    run: IntegrationRun,
) -> AsyncIterator[FoundryHttpClient]:
    user_token = await resolve_user_token_for_run(run)
    if user_token:
        client = FoundryHttpClient(access_token=user_token)
        try:
            yield client
        finally:
            await client.close()
    else:
        yield create_foundry_client()
