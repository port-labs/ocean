from litellm.clients.auth.abstract_authenticator import AbstractAuthenticator


class BearerAuthenticator(AbstractAuthenticator):
    def __init__(self, token: str) -> None:
        self._token = token.strip()
        if not self._token:
            raise ValueError("LiteLLM access token is empty")

    async def get_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
