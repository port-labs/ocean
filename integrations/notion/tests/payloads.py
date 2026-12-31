"""Notion objects shaped like the API reference (Notion-Version 2025-09-03)."""

from typing import Any

USER_ID = "c2f20311-9e54-4d11-8c79-7398424ae41e"
DATABASE_ID = "248104cd-477e-80fd-b757-e945d38000bd"
DATA_SOURCE_ID = "248104cd-477e-80af-bc30-000bd28de8f9"
PAGE_ID = "be633bf1-dfa0-436d-b259-571129a590e5"
CHILD_PAGE_ID = "59833787-2cf9-4fdf-8782-e53db20768a5"
COMMENT_ID = "249911a1-25e8-80b5-a2b1-001d9e2b6839"


def rich_text(text: str) -> list[dict[str, Any]]:
    return [
        {
            "type": "text",
            "text": {"content": text, "link": None},
            "plain_text": text,
            "href": None,
        }
    ]


def user(user_id: str = USER_ID, name: str = "Ada Lovelace") -> dict[str, Any]:
    return {
        "object": "user",
        "id": user_id,
        "type": "person",
        "name": name,
        "avatar_url": "https://example.test/ada.png",
        "person": {"email": "ada@example.test"},
    }


def database(database_id: str = DATABASE_ID) -> dict[str, Any]:
    return {
        "object": "database",
        "id": database_id,
        "title": rich_text("Tasks"),
        "description": rich_text("Everything we're working on"),
        "parent": {"type": "page_id", "page_id": PAGE_ID},
        "is_inline": False,
        "in_trash": False,
        "data_sources": [{"id": DATA_SOURCE_ID, "name": "Tasks"}],
        "created_time": "2026-12-01T10:00:00.000Z",
        "last_edited_time": "2026-12-20T10:00:00.000Z",
        "url": f"https://app.notion.com/p/{database_id.replace('-', '')}",
        "public_url": None,
    }


def data_source(data_source_id: str = DATA_SOURCE_ID) -> dict[str, Any]:
    return {
        "object": "data_source",
        "id": data_source_id,
        "title": rich_text("Tasks"),
        "description": [],
        "parent": {"type": "database_id", "database_id": DATABASE_ID},
        "database_parent": {"type": "page_id", "page_id": PAGE_ID},
        "in_trash": False,
        "created_time": "2026-12-01T10:00:00.000Z",
        "last_edited_time": "2026-12-20T10:00:00.000Z",
        "created_by": {"object": "user", "id": USER_ID},
        "last_edited_by": {"object": "user", "id": USER_ID},
        "url": f"https://app.notion.com/p/{data_source_id.replace('-', '')}",
        "properties": {
            "Name": {"id": "title", "name": "Name", "type": "title", "title": {}},
            "Status": {
                "id": "stat",
                "name": "Status",
                "type": "status",
                "status": {
                    "options": [
                        {"id": "1", "name": "Not started", "color": "default"},
                        {"id": "2", "name": "In progress", "color": "blue"},
                        {"id": "3", "name": "Done", "color": "green"},
                    ],
                    "groups": [],
                },
            },
        },
    }


def page(
    page_id: str = CHILD_PAGE_ID, status: str | None = "In progress"
) -> dict[str, Any]:
    return {
        "object": "page",
        "id": page_id,
        "created_time": "2026-12-02T10:00:00.000Z",
        "last_edited_time": "2026-12-21T10:00:00.000Z",
        "created_by": {"object": "user", "id": USER_ID},
        "last_edited_by": {"object": "user", "id": USER_ID},
        "in_trash": False,
        "parent": {
            "type": "data_source_id",
            "data_source_id": DATA_SOURCE_ID,
            "database_id": DATABASE_ID,
        },
        "properties": {
            "Name": {"id": "title", "type": "title", "title": rich_text("Ship it")},
            "Status": {
                "id": "stat",
                "type": "status",
                "status": (
                    {"id": "2", "name": status, "color": "blue"} if status else None
                ),
            },
        },
        "url": f"https://app.notion.com/p/Ship-it-{page_id.replace('-', '')}",
        "public_url": None,
    }


def workspace_page(page_id: str = PAGE_ID) -> dict[str, Any]:
    return {
        **page(page_id),
        "parent": {"type": "workspace", "workspace": True},
        "properties": {
            "title": {"id": "title", "type": "title", "title": rich_text("Home")}
        },
    }


def comment(
    comment_id: str = COMMENT_ID, page_id: str = CHILD_PAGE_ID
) -> dict[str, Any]:
    return {
        "object": "comment",
        "id": comment_id,
        "parent": {"type": "page_id", "page_id": page_id},
        "discussion_id": "f1407351-36f5-4c49-a13c-49f8ba11776d",
        "created_time": "2026-12-03T10:00:00.000Z",
        "last_edited_time": "2026-12-03T10:00:00.000Z",
        "created_by": {"object": "user", "id": USER_ID},
        "rich_text": rich_text("Looks good to me"),
    }


def event(
    event_type: str, entity_id: str, entity_type: str, **data: Any
) -> dict[str, Any]:
    """A webhook payload as Notion delivers it: ids only, no object."""
    return {
        "id": "1782edd6-a853-4d4a-b02c-9c8c16f28e53",
        "timestamp": "2026-12-28T10:00:00.000Z",
        "workspace_id": "13950b26-c203-4f3b-b97d-93ec06319565",
        "subscription_id": "29d75c0d-5546-4414-8459-7b7a92f1fc4b",
        "integration_id": "0ef2e0e1-9a7c-4b5c-8d4e-4f4c1d6a1f2b",
        "api_version": "2025-09-03",
        "type": event_type,
        "authors": [{"id": USER_ID, "type": "person"}],
        "attempt_number": 1,
        "entity": {"id": entity_id, "type": entity_type},
        "data": data,
    }
