import hashlib
import json
import re
from typing import Any, Optional

from loguru import logger

from jfrog.clients.client import JFrogClient
from jfrog.helpers.exceptions import (
    JFrogApiError,
    JFrogAuthenticationError,
    JFrogPermissionError,
)

SUBSCRIPTIONS_ENDPOINT = "event/api/v1/subscriptions"
INTEGRATION_HEADER = "X-Port-Integration"

_REPO_CRITERIA = {
    "anyLocal": True,
    "anyRemote": False,
    "anyFederated": True,
    "repoKeys": [],
    "includePatterns": [],
    "excludePatterns": [],
}

# Files the artifact kind doesn't sync, as Ant patterns on the path in the
# repository: Docker layers and manifests (images are covered by Docker
# events) and package-manager metadata folders such as `.npm`.
ARTIFACT_EXCLUDE_PATTERNS = ["**/sha256__*", "**/*manifest.json", ".*/**"]

# Key suffix -> (event domain, event types, criteria, works in a project).
# JFrog allows one domain per subscription.
SUBSCRIPTION_DOMAINS: dict[str, tuple[str, list[str], dict[str, Any], bool]] = {
    "artifact": (
        "artifact",
        ["deployed", "deleted", "moved", "copied"],
        {**_REPO_CRITERIA, "excludePatterns": ARTIFACT_EXCLUDE_PATTERNS},
        True,
    ),
    "docker": ("docker", ["pushed", "deleted", "promoted"], _REPO_CRITERIA, True),
    "build": (
        "build",
        ["uploaded", "deleted", "promoted"],
        {
            "anyBuild": True,
            "selectedBuilds": [],
            "includePatterns": [],
            "excludePatterns": [],
        },
        True,
    ),
    # Project admins can't subscribe to Xray events, so org scope only.
    "xray-scan": ("xray_scan_status", ["done"], {}, False),
}


def key_prefix(integration_id: str) -> str:
    """Subscription keys must match ^[A-Za-z][A-Za-z0-9_-]+$."""
    return f"port-ocean-{re.sub(r'[^A-Za-z0-9_-]', '-', integration_id)}"


def owner_tag(integration_id: str) -> str:
    return f"Managed by Port Ocean integration {integration_id}. "


def desired_subscriptions(
    integration_id: str,
    webhook_url: str,
    secret: Optional[str],
    projects: Optional[list[str]] = None,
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

    scopes: list[Optional[str]] = list(projects) if projects else [None]
    subscriptions = []
    for project in scopes:
        for suffix, (
            domain,
            events,
            criteria,
            in_project,
        ) in SUBSCRIPTION_DOMAINS.items():
            if project and not in_project:
                continue
            subscription: dict[str, Any] = {
                "key": (
                    f"{prefix}-{project}-{suffix}" if project else f"{prefix}-{suffix}"
                ),
                "enabled": True,
                "event_filter": {
                    "domain": domain,
                    "event_types": events,
                    "criteria": criteria,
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
