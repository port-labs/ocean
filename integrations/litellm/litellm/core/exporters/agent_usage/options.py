from pydantic import BaseModel

from litellm.core.exporters.abstract_exporter import BaseOptions
from litellm.config.selectors import DEFAULT_LOOKBACK_DAYS


class AgentFilter(BaseModel):
    """One agent resource of the mapping: the agents it syncs."""

    query: str = "true"
    include_disabled: bool = True


class ListAgentUsageOptions(BaseOptions):
    lookback_days: int = DEFAULT_LOOKBACK_DAYS
    # The agent resources of the mapping, so usage relates only to agents the
    # agent kind syncs and Port creates no empty agent entity for the rest.
    # None outside a resync, where every listed agent relates.
    agent_filters: list[AgentFilter] | None = None
