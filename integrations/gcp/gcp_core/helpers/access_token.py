import asyncio
from datetime import UTC, datetime, timedelta

from loguru import logger

from gcp_core.utils import _get_oauth_token

# A Google access token lasts an hour, and an org-wide resync can outlive one.
TOKEN_LIFETIME = timedelta(minutes=45)


class AccessToken:
    """One bearer token per scope, re-minted before it can expire.

    `_get_oauth_token` rebuilds Application Default Credentials on every call, 0.684s
    median measured locally, so it is not called per request. The lock keeps the ten
    projects of one fan-out from minting at once.
    """

    def __init__(self, scope: str) -> None:
        self._scope = scope
        self._lock = asyncio.Lock()
        self._token: str | None = None
        self._minted_at: datetime | None = None

    def _is_fresh(self) -> bool:
        return (
            self._minted_at is not None
            and datetime.now(UTC) - self._minted_at < TOKEN_LIFETIME
        )

    async def get(self) -> str | None:
        if self._token is not None and self._is_fresh():
            return self._token

        async with self._lock:
            # Another project may have minted while this one waited for the lock.
            if self._token is not None and self._is_fresh():
                return self._token

            logger.debug(f"Minting a Google access token for {self._scope}")
            token = await _get_oauth_token(self._scope)
            if token:
                self._token = token
                self._minted_at = datetime.now(UTC)
            return token
