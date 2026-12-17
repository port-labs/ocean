import asyncio

from google.auth import default as google_auth_default
from google.auth.credentials import Credentials
from google.auth.transport.requests import Request as GoogleAuthRequest
from loguru import logger


class AccessToken:
    """One credential per scope, refreshed when Google says it has expired.

    Building Application Default Credentials is slow enough that it is not done per
    request. The credential tracks its own expiry, so nothing here has to guess a
    lifetime. The lock keeps the ten projects of one fan-out from refreshing at once.
    """

    def __init__(self, scope: str) -> None:
        self._scope = scope
        self._lock = asyncio.Lock()
        self._credentials: Credentials | None = None

    async def get(self) -> str | None:
        cached = self._credentials
        if cached is not None and cached.valid:
            return str(cached.token)

        credentials = await self._fresh_credentials()
        return str(credentials.token) if credentials.token else None

    async def _fresh_credentials(self) -> Credentials:
        async with self._lock:
            credentials = self._credentials
            if credentials is None:
                logger.debug(f"Building Google credentials for {self._scope}")
                credentials = await self._build()
                self._credentials = credentials

            if not credentials.valid:
                logger.debug(f"Refreshing the Google access token for {self._scope}")
                await asyncio.to_thread(credentials.refresh, GoogleAuthRequest())
            return credentials

    async def _build(self) -> Credentials:
        credentials, _ = await asyncio.to_thread(
            google_auth_default, scopes=[self._scope]
        )
        return credentials
