PERMISSIONS_DOCS_URL = "https://docs.litellm.ai/docs/proxy/virtual_keys"


class LitellmConfigError(Exception):
    """The proxy URL or token cannot be used."""


class LitellmRequestError(Exception):
    """A request was refused before it was sent."""


class LitellmResponseError(Exception):
    """The proxy answered with a body the client cannot read."""


class InvalidTokenError(Exception):
    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"LiteLLM rejected litellmAccessToken on {endpoint}. Check that it is the "
            "proxy master key or an active virtual key for this proxy. "
            f"See {PERMISSIONS_DOCS_URL}."
        )


class LitellmRecordError(Exception):
    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"LiteLLM returned a record from {endpoint} that is missing its "
            "identifier or does not match the expected fields. The sync stopped "
            "so the catalog is not updated from that payload."
        )


class MissingScopeError(Exception):
    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"Permission denied for {endpoint}. The LiteLLM key needs proxy admin "
            "access, or a virtual key that is allowed to read this resource. "
            f"See {PERMISSIONS_DOCS_URL}."
        )
