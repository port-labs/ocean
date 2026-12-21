from litellm.core.exporters.abstract_exporter import BaseOptions
from litellm.config.selectors import DEFAULT_LOOKBACK_DAYS


class ListAgentUsageOptions(BaseOptions):
    lookback_days: int = DEFAULT_LOOKBACK_DAYS
    # Which agents the agent kind puts in the catalog, so usage relates only
    # to those and Port creates no empty agent entity for the rest.
    relate_agents: bool = True
    relate_disabled_agents: bool = True
