from google.auth import exceptions as auth_exceptions

from gcp_core.actions.exceptions import (
    AccessTokenError,
    MissingAccessTokenError,
)
from gcp_core.utils import cloud_platform_token


async def access_token() -> str:
    """Get the integration's access token, with every failure as an action error."""
    try:
        token = await cloud_platform_token.get()
    except auth_exceptions.GoogleAuthError as error:
        raise AccessTokenError(
            f"The integration's Google credentials could not be read: {error}"
        ) from error
    if not token:
        raise MissingAccessTokenError(
            "The integration's credentials returned no Google access token"
        )
    return token
