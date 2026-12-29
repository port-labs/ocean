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


class IncompleteResultError(Exception):
    """Notion marked a listing incomplete, so it isn't the full set of objects.

    Raising fails the kind instead of letting Ocean treat the partial listing as
    complete and delete what's missing from Port.
    """

    def __init__(self, endpoint: str, reason: str | None) -> None:
        super().__init__(
            f"Notion returned an incomplete result for {endpoint} "
            f"({reason or 'no reason given'}). Narrow the resource with "
            "dataSourceIds so each listing stays under Notion's limits."
        )


class ListingNotFoundError(Exception):
    """Notion answered 404 to a listing, such as a selected data source that was
    deleted or isn't shared with the integration.

    Raising fails the kind instead of letting Ocean treat it as an empty listing
    and delete everything it held for that kind.
    """

    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"Notion returned 404 for {endpoint}: it was deleted or isn't shared "
            "with the integration. Share it with the connection, or remove it from "
            "the selector's dataSourceIds."
        )
