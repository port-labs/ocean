"""Notion API literals shared across the integration. See KNOWLEDGE.md for sources."""

DEFAULT_BASE_URL = "https://api.notion.com/v1"
# 2025-09-03 splits databases into a database container and one or more data
# sources. Properties (the schema) live on the data source.
NOTION_VERSION = "2025-09-03"
NOTION_VERSION_HEADER = "Notion-Version"

# Notion caps page_size at 100 on every paginated endpoint.
PAGE_SIZE = 100

# Notion allows an average of three requests per second per integration.
REQUESTS_PER_SECOND = 3.0
MAX_CONCURRENT_REQUESTS = 3

# Live events
WEBHOOK_PATH = "/webhook"
SIGNATURE_HEADER = "x-notion-signature"
SIGNATURE_PREFIX = "sha256="

DOCS_CAPABILITIES_URL = "https://developers.notion.com/reference/capabilities"
