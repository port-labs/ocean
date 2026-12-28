from port_ocean.context.ocean import ocean

from notion.helpers.constants import WEBHOOK_PATH
from notion.webhook.webhook_processors.comment_webhook_processor import (
    CommentWebhookProcessor,
)
from notion.webhook.webhook_processors.data_source_webhook_processor import (
    DataSourceWebhookProcessor,
)
from notion.webhook.webhook_processors.database_webhook_processor import (
    DatabaseWebhookProcessor,
)
from notion.webhook.webhook_processors.ignored_events_webhook_processor import (
    IgnoredEventsWebhookProcessor,
)
from notion.webhook.webhook_processors.page_webhook_processor import (
    PageWebhookProcessor,
)
from notion.webhook.webhook_processors.verification_webhook_processor import (
    VerificationWebhookProcessor,
)

PROCESSORS = (
    VerificationWebhookProcessor,
    PageWebhookProcessor,
    DataSourceWebhookProcessor,
    DatabaseWebhookProcessor,
    CommentWebhookProcessor,
    IgnoredEventsWebhookProcessor,
)


def register_live_events() -> None:
    """Every Notion event arrives on one static path: <base url>/integration/webhook."""
    for processor in PROCESSORS:
        ocean.add_webhook_processor(WEBHOOK_PATH, processor)
