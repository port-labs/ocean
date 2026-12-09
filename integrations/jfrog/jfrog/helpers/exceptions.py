class JFrogApiError(Exception):
    """JFrog returned an error or a response the integration cannot use."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class JFrogAuthenticationError(JFrogApiError):
    """The access token was rejected (HTTP 401)."""


class JFrogPermissionError(JFrogApiError):
    """The access token lacks a permission for this endpoint (HTTP 403)."""


class JFrogConfigError(Exception):
    """The integration configuration is missing or invalid."""
