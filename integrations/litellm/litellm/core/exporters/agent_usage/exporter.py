from collections.abc import AsyncIterator
from typing import Any, NamedTuple

import jq  # type: ignore[import-not-found]
from loguru import logger

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT, public_agent
from litellm.core.exporters.agent_usage.models import (
    AgentActivityResponse,
    AgentLink,
)
from litellm.core.exporters.agent_usage.options import (
    AgentFilter,
    ListAgentUsageOptions,
)
from litellm.core.exporters.daily_activity import parse_daily_activity
from litellm.core.exporters.model_cost.exporter import date_range
from litellm.core.exporters.model_cost.models import DailyActivityParams
from litellm.helpers.exceptions import MissingScopeError

# Every day of the range in one response, like the model route.
AGENT_ACTIVITY_ENDPOINT = "agent/daily/activity/aggregated"


class AgentUsageExporter(AbstractExporter[ListAgentUsageOptions]):
    async def get_resources(
        self, options: ListAgentUsageOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        """Yield one record per day and agent id that had A2A calls.

        The proxy logs a call under the agent's id, or, when the id or name
        the caller sent matches no agent, under that raw string. So rows can
        name agents that never existed or were deleted. `agent_in_catalog`
        says whether the agent kind syncs the agent, so the mapping relates
        only to those and Port creates no empty agent entity. The per-API-key
        breakdown is left out.
        """
        activity = await read_agent_activity(self.client, options.lookback_days)
        if not any(day.entries for day in activity.results):
            return
        agents = await list_agent_links(self.client, options.agent_filters)
        for day in activity.results:
            records = []
            for agent_id, entry in day.entries.items():
                if not agent_id:
                    continue
                link = agents.get(agent_id)
                records.append(
                    {
                        "date": day.date.isoformat(),
                        "agent_id": agent_id,
                        # The proxy's name comes from its database only, so
                        # agents defined in its config fall back to the list.
                        "agent_name": entry.metadata.agent_name
                        or (link.name if link else None),
                        "agent_in_catalog": link.in_catalog if link else False,
                        **entry.metrics.model_dump(),
                    }
                )
            if records:
                yield records


async def read_agent_activity(
    client: LiteLLMClient, lookback_days: int
) -> AgentActivityResponse:
    start, end = date_range(lookback_days)
    payload = await client.send_api_request(
        AGENT_ACTIVITY_ENDPOINT,
        # Same query as model cost, but the per-agent breakdown is what is
        # read here, so the proxy must build it.
        params=DailyActivityParams(
            start_date=start, end_date=end, include_entity_breakdown=True
        ).model_dump(mode="json"),
    )
    return parse_daily_activity(
        payload, AgentActivityResponse, AGENT_ACTIVITY_ENDPOINT, "per-agent"
    )


async def list_agent_links(
    client: LiteLLMClient, agent_filters: list[AgentFilter] | None
) -> dict[str, AgentLink]:
    """The proxy's agents by id, or none when the key cannot list them.

    Whether the agent kind syncs each agent is worked out here, once per
    agent, rather than for every day or session it has usage in.
    """
    try:
        items = await client.send_list_request(AGENTS_ENDPOINT)
    except MissingScopeError:
        logger.warning("Skipping LiteLLM agent relations: the key cannot list agents")
        return {}
    filters = _compile_filters(agent_filters)
    agents: dict[str, AgentLink] = {}
    for item in items:
        # The fields the agent kind syncs, which its queries run on.
        record = public_agent(item)
        if record is None:
            continue
        name = record.get("agent_name")
        agents[record["agent_id"]] = AgentLink(
            name=name if isinstance(name, str) and name else None,
            in_catalog=_in_catalog(record, filters),
        )
    return agents


class CompiledFilter(NamedTuple):
    """One agent resource's selector, with its query compiled."""

    # None for a query jq cannot compile, which keeps no agent.
    program: Any
    include_disabled: bool


def _compile_filters(
    agent_filters: list[AgentFilter] | None,
) -> list[CompiledFilter] | None:
    """Compile each agent resource's query once per resync, not per agent."""
    if agent_filters is None:
        # Only outside a resync (tests, direct calls): there is no mapping to
        # check, so every listed agent relates. Resyncs always pass filters.
        return None
    return [
        CompiledFilter(_compile(f.query), f.include_disabled) for f in agent_filters
    ]


def _compile(query: str) -> Any:
    try:
        return jq.compile(query)
    except ValueError:
        return None


def _in_catalog(agent: RAW_ITEM, filters: list[CompiledFilter] | None) -> bool:
    """Whether an agent resource's selector keeps the agent.

    Ocean keeps an item only when the query returns `true`, and so does this.
    The query sees the agent as listed, before the agent kind resolves its
    MCP server and skill names to ids.
    """
    if filters is None:
        return True
    enabled = agent.get("enabled") is not False
    return any(
        (enabled or f.include_disabled) and _passes(f.program, agent) for f in filters
    )


def _passes(program: Any, agent: RAW_ITEM) -> bool:
    if program is None:
        return False
    try:
        return program.input_value(agent).first() is True
    except ValueError:
        return False
