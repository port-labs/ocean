from jfrog.helpers.constants import ACCESS_TOKENS_DOCS_URL, REQUIRED_PERMISSIONS


class JFrogApiError(Exception):
    """JFrog returned an error or a response the integration cannot use."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class JFrogAuthenticationError(JFrogApiError):
    """The access token was rejected (HTTP 401)."""


class JFrogPermissionError(JFrogApiError):
    """The access token lacks a permission for this endpoint (HTTP 403)."""

    def __init__(self, method: str, endpoint: str) -> None:
        permission = next(
            (
                needed
                for prefix, needed in REQUIRED_PERMISSIONS.items()
                if endpoint.lstrip("/").startswith(prefix)
            ),
            "the permission this endpoint requires",
        )
        super().__init__(
            f"JFrog denied {method} '{endpoint}' (HTTP 403). Grant the access "
            f"token {permission}. See {ACCESS_TOKENS_DOCS_URL}.",
            status_code=403,
        )
        self.endpoint = endpoint


class JFrogConfigError(Exception):
    """The integration configuration is missing or invalid."""
