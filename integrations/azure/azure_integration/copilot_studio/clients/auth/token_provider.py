from azure.identity.aio import DefaultAzureCredential


class AzureTokenProvider:
    """Bearer tokens for Copilot Studio APIs from the integration's Entra service principal.

    Uses the same DefaultAzureCredential setup as the rest of the Azure integration
    (AZURE_CLIENT_ID / AZURE_CLIENT_SECRET / AZURE_TENANT_ID). Only the scope differs per API;
    azure-identity caches and refreshes tokens per scope.
    """

    def __init__(self) -> None:
        self._credential: DefaultAzureCredential | None = None

    async def authorization_headers(self, scope: str) -> dict[str, str]:
        if self._credential is None:
            self._credential = DefaultAzureCredential()
        token = await self._credential.get_token(scope)
        return {"Authorization": f"Bearer {token.token}"}

    async def close(self) -> None:
        if self._credential is not None:
            await self._credential.close()
            self._credential = None
