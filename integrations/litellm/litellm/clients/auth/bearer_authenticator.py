from litellm.clients.auth.abstract_authenticator import AbstractAuthenticator
from litellm.helpers.constants import PERMISSIONS_DOCS_URL
from litellm.helpers.exceptions import LitellmConfigError


class BearerAuthenticator(AbstractAuthenticator):
    def __init__(self, token: str) -> None:
        self._token = token.strip()
        if not self._token:
            raise LitellmConfigError(
                "litellmAccessToken is empty. Set it to the LiteLLM proxy master "
                f"key or a virtual key that can read the synced resources. See {PERMISSIONS_DOCS_URL}."
            )

    async def get_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
