"""The webhook verification token: Notion's signing secret for live events.

Notion sends it once, to the webhook URL, when a subscription is created, and
someone must paste it back into Notion's Verify dialog. The integration keeps
it so signatures can be checked right away, and on Port's hosted runtime also
stores it as an organization secret that ``notionWebhookVerificationToken``
points at, so nobody has to copy it into the integration's settings.
"""

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean

CONFIG_KEY = "notion_webhook_verification_token"
SPEC_KEY = "notionWebhookVerificationToken"

_captured: dict[str, str] = {}


def current_verification_token() -> str | None:
    """The configured token, else the one captured from Notion in this process."""
    return ocean.integration_config.get(CONFIG_KEY) or _captured.get(CONFIG_KEY)


def secret_name() -> str:
    """Named the way Port's install form names an integration's secrets."""
    integration = ocean.config.integration
    return (
        (f"_{integration.identifier}_{integration.type}_webhook_verification_token")
        .replace("-", "_")
        .upper()
    )


async def capture_verification_token(token: str) -> str | None:
    """Keep the token and, on the hosted runtime, store it as an org secret.

    Returns the org secret's name when it was stored, else ``None``.
    """
    _captured[CONFIG_KEY] = token
    if not ocean.app.is_saas():
        return None
    name = secret_name()
    try:
        await ocean.port_client.upsert_organization_secret(
            secret_name=name,
            secret_value=token,
            description="Notion webhook verification token for Port Ocean live events",
        )
        await ocean.port_client.patch_integration(
            spec={"integrationSpec": {SPEC_KEY: name}}
        )
    except httpx.HTTPError as error:
        # The token itself is never part of this message.
        logger.error(
            f"Couldn't store the Notion verification token as org secret '{name}': "
            f"{type(error).__name__}. Set {SPEC_KEY} on the integration manually."
        )
        return None
    return name


def forget_captured_token() -> None:
    """For tests."""
    _captured.clear()
