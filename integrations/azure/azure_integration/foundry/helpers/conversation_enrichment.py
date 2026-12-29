from __future__ import annotations

from typing import Any

from azure_integration.foundry.models.responses import Response


def enrich_with_latest_response(
    conversation: dict[str, Any], response: Response | None
) -> None:
    if response and response.id:
        conversation["__latestResponse"] = response.to_raw()
