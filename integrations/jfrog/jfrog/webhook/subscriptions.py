import hashlib
import json
import re
from typing import Any

from loguru import logger
from port_ocean.context.ocean import ocean

from jfrog.clients.client_factory import create_jfrog_client
from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.core.live_events import LiveEvents
from jfrog.core.registry import all_live_events
from jfrog.helpers.constants import WEBHOOK_PATH
from jfrog.helpers.exceptions import (
    JFrogApiError,
    JFrogAuthenticationError,
    JFrogPermissionError,
)

SUBSCRIPTIONS_ENDPOINT = "event/api/v1/subscriptions"
INTEGRATION_HEADER = "X-Port-Integration"


def key_prefix(integration_id: str) -> str:
    """Subscription keys must match ^[A-Za-z][A-Za-z0-9_-]+$."""
    return f"port-ocean-{re.sub(r'[^A-Za-z0-9_-]', '-', integration_id)}"


def owner_tag(integration_id: str) -> str:
    return f"Managed by Port Ocean integration {integration_id}. "


def desired_subscriptions(
    integration_id: str,
    webhook_url: str,
    secret: str | None,
    projects: list[str] | None = None,
    live_events: list[LiveEvents] | None = None,
) -> list[dict[str, Any]]:
    """The subscriptions this integration should own.

    Org-wide by default: one per domain. With ``projects``, one per domain
    per project, which works with a Project Admin token.
    """
    prefix = key_prefix(integration_id)
    handler: dict[str, Any] = {
        "handler_type": "webhook",
        "url": webhook_url,
        "use_secret_for_signing": bool(secret),
        "custom_http_headers": [{"name": INTEGRATION_HEADER, "value": integration_id}],
    }
    if secret:
        handler["secret"] = secret

    scopes: list[str | None] = list(projects) if projects else [None]
    subscriptions = []
    for project in scopes:
        for events in all_live_events() if live_events is None else live_events:
            if project and not events.project_scoped:
                continue
            suffix = events.key
            subscription: dict[str, Any] = {
                "key": (
                    f"{prefix}-{project}-{suffix}" if project else f"{prefix}-{suffix}"
                ),
                "enabled": True,
                "event_filter": {
                    "domain": events.domain,
                    "event_types": list(events.event_types),
                    "criteria": events.criteria,
                },
                "handlers": [handler],
            }
            if project:
                subscription["project_key"] = project
            # JFrog never returns the secret, so a fingerprint of the whole
            # desired body (secret included) is how a change is detected.
            fingerprint = hashlib.sha256(
                json.dumps(subscription, sort_keys=True).encode()
            ).hexdigest()[:16]
            subscription["description"] = (
                f"{owner_tag(integration_id)}cfg={fingerprint}"
            )
            subscriptions.append(subscription)
    return subscriptions


async def reconcile_subscriptions(
    client: JFrogClient, integration_id: str, desired: list[dict[str, Any]]
) -> None:
    """Create missing subscriptions, update changed ones and delete the ones
    this integration created that are no longer wanted."""
    try:
        existing = {
            subscription["key"]: subscription
            for subscription in await client.send_api_request(SUBSCRIPTIONS_ENDPOINT)
            or []
        }
    except JFrogPermissionError:
        logger.warning(
            "The access token can't manage webhooks (needs admin, the Manage "
            "Webhooks role, or Project Admin for project scope). Live events "
            "are off; data still updates on every resync."
        )
        return
    except JFrogAuthenticationError:
        raise
    except JFrogApiError as error:
        logger.warning(f"Could not list JFrog webhook subscriptions: {error}")
        return

    for subscription in desired:
        key = subscription["key"]
        current = existing.get(key)
        try:
            if current is None:
                await client.send_api_request(
                    SUBSCRIPTIONS_ENDPOINT, method="POST", json_data=subscription
                )
                logger.info(f"Created JFrog webhook subscription {key}")
            elif current.get("description") != subscription[
                "description"
            ] or not current.get("enabled"):
                body = {
                    k: v
                    for k, v in subscription.items()
                    if k not in ("key", "project_key")
                }
                await client.send_api_request(
                    f"{SUBSCRIPTIONS_ENDPOINT}/{key}", method="PUT", json_data=body
                )
                logger.info(f"Updated JFrog webhook subscription {key}")
        except JFrogApiError as error:
            logger.warning(f"Could not create or update subscription {key}: {error}")

    # Only touch subscriptions this integration created: the key prefix alone
    # would also match another integration named e.g. "<id>-prod".
    wanted = {subscription["key"] for subscription in desired}
    owner = owner_tag(integration_id)
    for key, subscription in existing.items():
        if key not in wanted and (subscription.get("description") or "").startswith(
            owner
        ):
            try:
                await client.send_api_request(
                    f"{SUBSCRIPTIONS_ENDPOINT}/{key}", method="DELETE"
                )
                logger.info(f"Deleted JFrog webhook subscription {key}")
            except JFrogApiError as error:
                logger.warning(f"Could not delete subscription {key}: {error}")


async def setup_webhook_subscriptions() -> None:
    """Reconcile the JFrog subscriptions that deliver live events, unless
    the integration can't receive them or the user manages them."""
    if ocean.event_listener_type == "ONCE":
        logger.info("Skipping webhook subscriptions because the event listener is ONCE")
        return
    config = ocean.integration_config
    if not config.get("manage_webhooks", True):
        logger.info("manageWebhooks is off; skipping webhook subscriptions")
        return
    # A stray space in OCEAN__BASE_URL would end up in the subscription URL.
    base_url = (ocean.app.base_url or "").strip().rstrip("/")
    if not base_url:
        logger.warning("No base URL is set; skipping webhook subscriptions")
        return
    if not config.get("webhook_secret"):
        logger.warning(
            "No webhookSecret is set: JFrog events will be accepted unsigned."
        )
    integration_id = ocean.config.integration.identifier
    desired = desired_subscriptions(
        integration_id,
        webhook_url=f"{base_url}/integration{WEBHOOK_PATH}",
        secret=config.get("webhook_secret"),
        projects=config.get("webhook_projects") or None,
    )
    await reconcile_subscriptions(create_jfrog_client(), integration_id, desired)
