from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from jfrog.core.live_events import LiveEvents
from jfrog.helpers.exceptions import JFrogPermissionError
from jfrog.webhook.subscriptions import (
    desired_subscriptions,
    key_prefix,
    reconcile_subscriptions,
    setup_webhook_subscriptions,
)
from tests.helpers import mock_client

URL = "https://ocean.example.com/integration/webhook"
# Three domains, one of them org-wide only, independent of the registered kinds.
LIVE_EVENTS = [
    LiveEvents(key="a", domain="a", event_types=("created",)),
    LiveEvents(key="b", domain="b", event_types=("created",)),
    LiveEvents(key="c", domain="c", event_types=("done",), project_scoped=False),
]


def test_key_prefix_matches_jfrog_key_pattern() -> None:
    assert key_prefix("my jfrog.prod") == "port-ocean-my-jfrog-prod"


def test_org_wide_subscriptions() -> None:
    subscriptions = desired_subscriptions("jfrog", URL, "s3cret")
    [artifact] = subscriptions
    assert artifact["key"] == "port-ocean-jfrog-artifact"
    handler = artifact["handlers"][0]
    assert handler["url"] == URL
    assert handler["secret"] == "s3cret"
    assert handler["use_secret_for_signing"] is True
    assert all("project_key" not in s for s in subscriptions)
    # Docker layers and manifests don't reach the artifact processor.
    event_filter = artifact["event_filter"]
    assert "**/sha256__*" in event_filter["criteria"]["excludePatterns"]
    assert event_filter["event_types"] == ["deployed", "deleted", "moved", "copied"]


def test_project_subscriptions_skip_org_only_domains() -> None:
    subscriptions = desired_subscriptions(
        "jfrog", URL, None, projects=["payments"], live_events=LIVE_EVENTS
    )
    assert sorted(s["key"] for s in subscriptions) == [
        "port-ocean-jfrog-payments-a",
        "port-ocean-jfrog-payments-b",
    ]
    assert {s["project_key"] for s in subscriptions} == {"payments"}
    assert "secret" not in subscriptions[0]["handlers"][0]


def test_fingerprint_changes_with_secret() -> None:
    first = desired_subscriptions("jfrog", URL, "a")[0]["description"]
    assert first == desired_subscriptions("jfrog", URL, "a")[0]["description"]
    assert first != desired_subscriptions("jfrog", URL, "b")[0]["description"]


async def test_reconcile_creates_updates_and_deletes() -> None:
    desired = desired_subscriptions("jfrog", URL, "s3cret", live_events=LIVE_EVENTS)
    existing: list[dict[str, Any]] = [
        # Up to date: left alone.
        {**desired[0], "secret": ""},
        # Changed (e.g. rotated secret): replaced.
        {**desired[1], "description": "old"},
        # Ours but no longer wanted: deleted.
        {
            "key": "port-ocean-jfrog-old",
            "description": desired[0]["description"],
        },
        # Another integration's, same prefix: kept.
        {
            "key": "port-ocean-jfrog-prod-a",
            "description": "Managed by Port Ocean integration jfrog-prod. cfg=x",
        },
    ]
    client = mock_client(
        {
            "event/api/v1/subscriptions": lambda **kwargs: (
                existing if not kwargs else None
            )
        }
    )
    await reconcile_subscriptions(client, "jfrog", desired)

    calls = [
        (c.args[0], c.kwargs.get("method", "GET"))
        for c in client.send_api_request.await_args_list
    ]
    assert calls == [
        ("event/api/v1/subscriptions", "GET"),
        ("event/api/v1/subscriptions/port-ocean-jfrog-b", "PUT"),
        ("event/api/v1/subscriptions", "POST"),
        ("event/api/v1/subscriptions/port-ocean-jfrog-old", "DELETE"),
    ]
    put_body = client.send_api_request.await_args_list[1].kwargs["json_data"]
    assert "key" not in put_body and put_body["handlers"][0]["secret"] == "s3cret"


async def test_reconcile_without_permission_does_nothing() -> None:
    def forbidden(**_: Any) -> None:
        raise JFrogPermissionError("GET", "event/api/v1/subscriptions")

    client = mock_client({"event/api/v1/subscriptions": forbidden})
    await reconcile_subscriptions(
        client, "jfrog", desired_subscriptions("jfrog", URL, None)
    )
    assert client.send_api_request.await_count == 1


@pytest.mark.parametrize("enabled", [False])
async def test_reconcile_reenables_disabled_subscription(enabled: bool) -> None:
    desired = desired_subscriptions("jfrog", URL, None)[:1]
    client = mock_client(
        {
            "event/api/v1/subscriptions": lambda **kwargs: (
                [{**desired[0], "enabled": enabled}] if not kwargs else None
            )
        }
    )
    await reconcile_subscriptions(client, "jfrog", desired)
    assert client.send_api_request.await_args_list[-1].kwargs["method"] == "PUT"


def setup_ocean(ocean: MagicMock, base_url: str | None, **config: Any) -> None:
    ocean.event_listener_type = "WEBHOOKS_ONLY"
    ocean.app.base_url = base_url
    ocean.integration_config = {"webhook_secret": "s3cret", **config}
    ocean.config.integration.identifier = "jfrog"


async def test_setup_subscribes_the_integration_webhook_path() -> None:
    with (
        patch("jfrog.webhook.subscriptions.ocean") as ocean,
        patch("jfrog.webhook.subscriptions.create_jfrog_client"),
        patch("jfrog.webhook.subscriptions.reconcile_subscriptions") as reconcile,
    ):
        setup_ocean(ocean, " https://ocean.example.com/ ")
        await setup_webhook_subscriptions()
    [_, integration_id, desired] = reconcile.await_args_list[-1].args
    assert integration_id == "jfrog"
    assert {s["handlers"][0]["url"] for s in desired} == {URL}


@pytest.mark.parametrize(
    "base_url, config",
    [(None, {}), ("https://ocean.example.com", {"manage_webhooks": False})],
)
async def test_setup_is_skipped(base_url: str | None, config: dict[str, Any]) -> None:
    with (
        patch("jfrog.webhook.subscriptions.ocean") as ocean,
        patch("jfrog.webhook.subscriptions.reconcile_subscriptions") as reconcile,
    ):
        setup_ocean(ocean, base_url, **config)
        await setup_webhook_subscriptions()
    reconcile.assert_not_awaited()
