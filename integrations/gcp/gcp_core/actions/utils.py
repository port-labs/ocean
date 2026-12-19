from google.auth import exceptions as auth_exceptions

from gcp_core.actions.exceptions import AccessTokenError, MissingAccessTokenError
from gcp_core.utils import cloud_platform_token

# The agent's own words reach a Port run message, which the client facade truncates nowhere.
MAX_AGENT_TEXT_CHARS = 2000


async def access_token() -> str:
    """The credential every action reads, shared with the resync.

    Every credential failure is typed here rather than at the call sites, so none of them reports
    a stack trace to whoever triggered the run.
    """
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
