from litellm.helpers.constants import PERMISSIONS_DOCS_URL


class MissingScopeError(Exception):
    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"Permission denied for {endpoint}. The LiteLLM key needs proxy admin "
            "access, or a virtual key that is allowed to read this resource. "
            f"See {PERMISSIONS_DOCS_URL}."
        )
