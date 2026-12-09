from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from jfrog.helpers.exceptions import JFrogPermissionError
from jfrog.webhook.subscriptions import (
    desired_subscriptions,
    key_prefix,
    reconcile_subscriptions,
    setup_webhook_subscriptions,
)
from tests.helpers import mock_client

URL = "https://ocean.example.com/integration/webhook"


def test_key_prefix_matches_jfrog_key_pattern() -> None:
    assert key_prefix("my jfrog.prod") == "port-ocean-my-jfrog-prod"


def test_org_wide_subscriptions() -> None:
    subscriptions = desired_subscriptions("jfrog", URL, "s3cret")
    by_key = {s["key"]: s for s in subscriptions}
    assert sorted(by_key) == [
        "port-ocean-jfrog-artifact",
        "port-ocean-jfrog-build",
        "port-ocean-jfrog-docker",
        "port-ocean-jfrog-xray-scan",
    ]
    handler = by_key["port-ocean-jfrog-artifact"]["handlers"][0]
    assert handler["url"] == URL
    assert handler["secret"] == "s3cret"
    assert handler["use_secret_for_signing"] is True
    assert all("project_key" not in s for s in subscriptions)
    # Docker layers and manifests don't reach the artifact processor.
    artifact_criteria = by_key["port-ocean-jfrog-artifact"]["event_filter"]["criteria"]
    assert "**/sha256__*" in artifact_criteria["excludePatterns"]
    docker = by_key["port-ocean-jfrog-docker"]["event_filter"]
    assert docker["criteria"]["excludePatterns"] == []
    assert docker["event_types"] == ["pushed", "deleted", "promoted"]


def test_project_subscriptions_skip_xray() -> None:
    subscriptions = desired_subscriptions("jfrog", URL, None, projects=["payments"])
    assert sorted(s["key"] for s in subscriptions) == [
        "port-ocean-jfrog-payments-artifact",
        "port-ocean-jfrog-payments-build",
        "port-ocean-jfrog-payments-docker",
    ]
    assert {s["project_key"] for s in subscriptions} == {"payments"}
    assert "secret" not in subscriptions[0]["handlers"][0]


def test_fingerprint_changes_with_secret() -> None:
    first = desired_subscriptions("jfrog", URL, "a")[0]["description"]
    assert first == desired_subscriptions("jfrog", URL, "a")[0]["description"]
    assert first != desired_subscriptions("jfrog", URL, "b")[0]["description"]


async def test_reconcile_creates_updates_and_deletes() -> None:
    desired = desired_subscriptions("jfrog", URL, "s3cret")
    existing: list[dict[str, Any]] = [
        # Up to date: left alone.
        {**desired[0], "secret": ""},
        # Changed (e.g. rotated secret): replaced.
        {**desired[1], "description": "old"},
        # Ours but no longer wanted: deleted.
        {
            "key": "port-ocean-jfrog-artifact-property",
            "description": desired[0]["description"],
        },
        # Another integration's, same prefix: kept.
        {
            "key": "port-ocean-jfrog-prod-docker",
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
        ("event/api/v1/subscriptions/port-ocean-jfrog-docker", "PUT"),
        ("event/api/v1/subscriptions", "POST"),
        ("event/api/v1/subscriptions", "POST"),
        ("event/api/v1/subscriptions/port-ocean-jfrog-artifact-property", "DELETE"),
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
