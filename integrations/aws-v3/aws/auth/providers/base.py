from abc import ABC, abstractmethod
from typing import Any
from aiobotocore.session import AioSession
from aiobotocore.credentials import AioRefreshableCredentials, AioCredentials

AioCredentialsType = AioCredentials | AioRefreshableCredentials | None


class CredentialProvider(ABC):
    """
    Base class for credential providers.
    """

    def __init__(self, config: dict[str, Any] = {}):
        self.config = config or {}
        # Long-lived session used as a factory for creating AWS service clients
        self.aws_client_factory_session = AioSession()

    def _new_session(self) -> AioSession:
        """Build a per-account session that shares one service-model cache.

        Credentials stay per session. Only botocore's data loader (the parsed,
        account-independent service models) is shared, which avoids caching the
        same models once per account.
        """
        session = AioSession()
        session.register_component(
            "data_loader",
            self.aws_client_factory_session.get_component("data_loader"),
        )
        return session

    @abstractmethod
    async def get_credentials(self, **kwargs: Any) -> AioCredentialsType: ...

    @abstractmethod
    async def get_session(self, **kwargs: Any) -> AioSession: ...

    @property
    @abstractmethod
    def is_refreshable(self) -> bool: ...
