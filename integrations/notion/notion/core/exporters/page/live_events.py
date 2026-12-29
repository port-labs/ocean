"""Notion webhook events that change a page. Payloads carry ids only, so every
event is re-fetched; a page that is gone or in the trash is deleted from Port.
``page.permissions_updated`` is re-fetched too: a page the connection can no
longer read comes back 404 and is deleted."""

PAGE_EVENTS = frozenset(
    {
        "page.created",
        "page.content_updated",
        "page.properties_updated",
        "page.moved",
        "page.deleted",
        "page.undeleted",
        "page.locked",
        "page.unlocked",
        "page.permissions_updated",
    }
)
