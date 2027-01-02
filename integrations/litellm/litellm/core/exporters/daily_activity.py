from typing import TypeVar

from pydantic import ValidationError

from litellm.core.exporters.agent_usage.models import AgentActivityResponse
from litellm.core.exporters.model_cost.models import DailyActivityResponse
from litellm.helpers.exceptions import LitellmResponseError

Activity = TypeVar("Activity", DailyActivityResponse, AgentActivityResponse)


def failing_fields(error: ValidationError) -> str:
    """Name the failing fields only: the values can hold key data."""
    fields = sorted({".".join(map(str, e["loc"])) for e in error.errors()})
    return ", ".join(fields[:5])


def parse_daily_activity(
    payload: object, response_type: type[Activity], endpoint: str, breakdown: str
) -> Activity:
    """Validate a daily activity response, or stop the sync.

    A partial response, or a day with requests but no breakdown, would make
    the resync delete that day's entities in Port.
    """
    try:
        activity = response_type.model_validate(payload)
    except ValidationError as error:
        raise LitellmResponseError(
            f"LiteLLM returned unexpected daily activity from {endpoint} at "
            f"{failing_fields(error)}. Check the proxy version."
        ) from None
    if activity.metadata.has_more:
        raise LitellmResponseError(
            f"LiteLLM returned only part of {endpoint}. Check the proxy version."
        )
    for day in activity.results:
        if day.metrics.api_requests and not day.entries:
            raise LitellmResponseError(
                f"LiteLLM reported requests on {day.date} from {endpoint} but no "
                f"{breakdown} breakdown. Check the proxy version."
            )
    return activity
