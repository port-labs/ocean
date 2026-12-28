from notion.helpers.constants import DOCS_CAPABILITIES_URL


class MissingIntegrationCredentialError(Exception):
    """A required configuration value is missing."""


class MissingCapabilityError(Exception):
    """Notion answered 403: the integration lacks a capability for this endpoint."""

    def __init__(self, endpoint: str, capability: str | None) -> None:
        hint = (
            f"the '{capability}' capability"
            if capability
            else "the capabilities this endpoint needs"
        )
        super().__init__(
            f"Notion denied access to {endpoint}. Give the integration {hint} in "
            f"its settings at https://www.notion.so/profile/integrations, and share "
            f"the pages you want to sync with it. See {DOCS_CAPABILITIES_URL}."
        )
