from unittest.mock import MagicMock, patch

from jfrog.helpers.constants import WEBHOOK_PATH
from jfrog.webhook.registry import WEBHOOK_PROCESSORS, register_live_events


def test_processors_are_registered_on_one_static_path() -> None:
    with patch("jfrog.webhook.registry.ocean", new=MagicMock()) as ocean:
        register_live_events()
    calls = ocean.add_webhook_processor.call_args_list
    assert [c.args for c in calls] == [(WEBHOOK_PATH, p) for p in WEBHOOK_PROCESSORS]
    # Each processor handles a different event domain.
    domains = [p.live_events.domain for p in WEBHOOK_PROCESSORS]
    assert len(set(domains)) == len(domains)
