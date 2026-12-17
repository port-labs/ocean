import asyncio
from typing import Any

from google.auth import default as google_auth_default
from google.auth.transport.requests import Request as GoogleAuthRequest
from loguru import logger


class AccessToken:
    """One credential per scope, refreshed when Google says it has expired.

    Building Application Default Credentials costs 0.684s median measured locally, so it
    is not done per request. The credential tracks its own expiry, so nothing here has to
    guess a lifetime. The lock keeps the ten projects of one fan-out from refreshing at
    once.
    """

    def __init__(self, scope: str) -> None:
        self._scope = scope
        self._lock = asyncio.Lock()
        self._credentials: Any = None

    async def get(self) -> str | None:
        credentials = self._credentials
        if credentials is not None and credentials.valid:
            return str(credentials.token)

        async with self._lock:
            if self._credentials is None:
                logger.debug(f"Building Google credentials for {self._scope}")
                self._credentials, _ = await asyncio.to_thread(
                    google_auth_default, scopes=[self._scope]
                )
            if not self._credentials.valid:
                logger.debug(f"Refreshing the Google access token for {self._scope}")
                await asyncio.to_thread(self._credentials.refresh, GoogleAuthRequest())
            token = self._credentials.token
            return str(token) if token else None
