from unittest.mock import patch

from notion.webhook import registry


def test_registers_every_processor_on_one_static_path() -> None:
    with patch("notion.webhook.registry.ocean.add_webhook_processor") as add:
        registry.register_live_events()
    assert [call.args for call in add.call_args_list] == [
        ("/webhook", processor) for processor in registry.PROCESSORS
    ]
