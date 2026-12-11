from litellm.helpers.constants import PERMISSIONS_DOCS_URL


class LitellmConfigError(Exception):
    """The proxy URL, token, or client type cannot be used."""


class LitellmRequestError(Exception):
    """A request was refused before it was sent."""


class LitellmResponseError(Exception):
    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"LiteLLM returned a list page from {endpoint} that did not match "
            "the expected data, has_more, and next_page shape. Check the proxy "
            "version and the endpoint."
        )


class MissingScopeError(Exception):
    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"Permission denied for {endpoint}. The LiteLLM key needs proxy admin "
            "access, or a virtual key that is allowed to read this resource. "
            f"See {PERMISSIONS_DOCS_URL}."
        )
