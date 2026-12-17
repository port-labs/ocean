import asyncio
from datetime import UTC, datetime, timedelta

from loguru import logger

from gcp_core.utils import _get_oauth_token

# A Google access token lasts an hour. It is replaced well inside that: an org-wide
# resync can outlive the hour, and a token that expires mid-run turns every subsequent
# request into a 401 that the retry re-sends with the same dead credential.
TOKEN_LIFETIME = timedelta(minutes=45)


class AccessToken:
    """One bearer token per scope, re-minted before it can expire.

    `_get_oauth_token` rebuilds Application Default Credentials on every call, 0.684s
    median measured locally, so minting per request is not free: the registry kinds alone
    would spend a minute of a fifty-project resync doing nothing else.

    The lock keeps the ten projects `iterate_per_project` runs at once from minting
    together, so the cost is paid once rather than ten times.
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
