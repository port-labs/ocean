from collections.abc import AsyncIterator

import jq  # type: ignore[import-not-found]
from loguru import logger
from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT, public_agent
from litellm.core.exporters.agent_usage.models import (
    AgentActivityResponse,
    AgentLink,
    ListedAgent,
)
from litellm.core.exporters.agent_usage.options import ListAgentUsageOptions
from litellm.core.exporters.model_cost.exporter import date_range
from litellm.core.exporters.model_cost.models import DailyActivityParams
from litellm.helpers.exceptions import LitellmResponseError, MissingScopeError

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
        start, end = date_range(options.lookback_days)
        payload = await self.client.send_api_request(
            AGENT_ACTIVITY_ENDPOINT,
            # Same query as model cost, but the per-agent breakdown is what is
            # read here, so the proxy must build it.
            params=DailyActivityParams(
                start_date=start, end_date=end, include_entity_breakdown=True
            ).model_dump(mode="json"),
        )
        try:
            activity = AgentActivityResponse.model_validate(payload)
        except ValidationError as error:
            # Name the failing fields only, as the model cost exporter does.
            fields = sorted({".".join(map(str, e["loc"])) for e in error.errors()})
            raise LitellmResponseError(
                f"LiteLLM returned unexpected agent activity from "
                f"{AGENT_ACTIVITY_ENDPOINT} at {', '.join(fields[:5])}. "
                "Check the proxy version."
            ) from None
        if activity.metadata.has_more:
            raise LitellmResponseError(
                f"LiteLLM returned only part of {AGENT_ACTIVITY_ENDPOINT}. "
                "Check the proxy version."
            )
        for day in activity.results:
            if day.metrics.api_requests and not day.breakdown.entities:
                # Yielding nothing for the day would delete its entities in Port.
                raise LitellmResponseError(
                    f"LiteLLM reported requests on {day.date} from "
                    f"{AGENT_ACTIVITY_ENDPOINT} but no per-agent breakdown. "
                    "Check the proxy version."
                )
        if not any(day.breakdown.entities for day in activity.results):
            return
        agents = await self._agents(options)
        for day in activity.results:
            records = []
            for agent_id, entry in day.breakdown.entities.items():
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

    async def _agents(self, options: ListAgentUsageOptions) -> dict[str, AgentLink]:
        """The proxy's agents by id, or none when the key cannot list them.

        Whether the agent kind syncs each agent is worked out here, once per
        agent, rather than for every day it has usage.
        """
        try:
            items = await self.client.send_list_request(AGENTS_ENDPOINT)
        except MissingScopeError:
            logger.warning(
                "Skipping LiteLLM agent usage relations: the key cannot list agents"
            )
            return {}
        agents: dict[str, AgentLink] = {}
        for item in items:
            # The fields the agent kind syncs, which its queries run on.
            record = public_agent(item)
            if record is None:
                continue
            try:
                agent = ListedAgent.model_validate(record)
            except ValidationError:
                logger.warning(
                    "Skipping a LiteLLM agent with an unexpected shape for agent "
                    "usage relations"
                )
                continue
            agents[agent.agent_id] = AgentLink(
                name=agent.agent_name or None,
                in_catalog=_in_catalog(agent, record, options),
            )
        return agents


def _in_catalog(
    agent: ListedAgent, record: RAW_ITEM, options: ListAgentUsageOptions
) -> bool:
    if options.agent_filters is None:
        return True
    return any(
        (agent.enabled is not False or f.include_disabled) and _passes(f.query, record)
        for f in options.agent_filters
    )


def _passes(query: str, agent: RAW_ITEM) -> bool:
    """Whether an agent resource's selector query keeps the agent.

    Ocean keeps an item only when the query returns `true`, and so does this.
    The query sees the agent as listed, before the agent kind resolves its
    MCP server and skill names to ids.
    """
    try:
        return jq.compile(query).input_value(agent).first() is True
    except ValueError:
        return False
