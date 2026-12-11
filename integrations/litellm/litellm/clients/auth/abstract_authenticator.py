from abc import ABC, abstractmethod


class AbstractAuthenticator(ABC):
    @abstractmethod
    async def get_headers(self) -> dict[str, str]: ...
