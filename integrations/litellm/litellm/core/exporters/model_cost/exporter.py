from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.model_cost.models import DailyActivityResponse
from litellm.core.exporters.model_cost.options import ListModelCostOptions
from litellm.helpers.exceptions import LitellmResponseError
from litellm.helpers.records import daily_identifier

# The aggregated route returns every day in the range in one response, so no
# day is split across pages (the paginated /user/daily/activity pages over
# raw spend rows, not days). Without a user_id, a key with admin view gets
# every user's spend; any other key gets only its own user's.
DAILY_ACTIVITY_ENDPOINT = "user/daily/activity/aggregated"

# The model group breakdown also counts calls that are not model calls, under
# labels the proxy writes to the spend log (verified on 1.113.1): A2A agent
# calls as `a2a_agent/<agent name>`, agents called as model `a2a/<agent name>`
# on the chat routes, MCP tool calls as `MCP: <tool>`, and calls
# with no model at all (failed agent calls, skill reads) under a placeholder.
NON_MODEL_PREFIXES = ("a2a_agent/", "a2a/", "MCP: ")
NO_MODEL_PLACEHOLDERS = frozenset({"unknown-model", "unknown-model-group"})


def is_model_group(name: str) -> bool:
    return (
        bool(name)
        and name not in NO_MODEL_PLACEHOLDERS
        and not name.startswith(NON_MODEL_PREFIXES)
    )


def date_range(lookback_days: int, today: datetime | None = None) -> tuple[str, str]:
    """Return the first and last UTC day to read, both included.

    The proxy buckets spend by UTC day, and today's bucket keeps growing, so
    each resync rewrites it with the latest totals.
    """
    end = (today or datetime.now(UTC)).date()
    start = end - timedelta(days=lookback_days - 1)
    return start.isoformat(), end.isoformat()


class ModelCostExporter(AbstractExporter[ListModelCostOptions]):
    async def get_resources(
        self, options: ListModelCostOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        """Yield one record per day and model group.

        The model group is the model name callers use on the proxy. Agent and
        MCP tool calls are left out (see NON_MODEL_PREFIXES). Each day also
        carries breakdowns by API key, provider, and endpoint; they are left
        out too, so key names and hashes never reach Port.
        """
        start, end = date_range(options.lookback_days)
        payload = await self.client.send_api_request(
            DAILY_ACTIVITY_ENDPOINT,
            params={
                "start_date": start,
                "end_date": end,
                # Per-user rows (with emails) and per-key rows are not read,
                # so the proxy is asked not to build them.
                "include_entity_breakdown": False,
                "api_key_limit": 1,
            },
        )
        try:
            activity = DailyActivityResponse.model_validate(payload)
        except ValidationError as error:
            # Name the failing fields only: the values can hold key data.
            fields = sorted({".".join(map(str, e["loc"])) for e in error.errors()})
            raise LitellmResponseError(
                f"LiteLLM returned unexpected daily activity from "
                f"{DAILY_ACTIVITY_ENDPOINT} at {', '.join(fields[:5])}. "
                "Check the proxy version."
            ) from None
        if activity.metadata.has_more:
            raise LitellmResponseError(
                f"LiteLLM returned only part of {DAILY_ACTIVITY_ENDPOINT}. "
                "Check the proxy version."
            )
        if activity.metadata.total_api_requests and not any(
            day.breakdown.model_groups for day in activity.results
        ):
            # Yielding nothing would delete every model cost entity in Port.
            raise LitellmResponseError(
                f"LiteLLM reported requests from {DAILY_ACTIVITY_ENDPOINT} but no "
                "model group breakdown. Check the proxy version."
            )
        records = [
            {
                "identifier": daily_identifier(day.date, model_group),
                "date": day.date,
                "model_group": model_group,
                **entry.metrics.model_dump(),
            }
            for day in activity.results
            for model_group, entry in day.breakdown.model_groups.items()
            if is_model_group(model_group)
        ]
        if records:
            yield records
