from abc import ABC, abstractmethod


class AbstractServiceNowAuthenticator(ABC):
    """Base class for ServiceNow authentication strategies."""

    # Probe sets this so a rejected token fails immediately instead of backing
    # off through the ServiceNow retry schedule.
    skip_retry: bool = False

    @abstractmethod
    async def get_headers(self) -> dict[str, str]:
        """Return headers needed for ServiceNow API authentication."""
        pass
