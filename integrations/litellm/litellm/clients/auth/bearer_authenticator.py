class BearerAuthenticator:
    def __init__(self, token: str) -> None:
        self._token = token.strip()

    async def get_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
