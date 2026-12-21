from litellm.config.selectors import DEFAULT_LOOKBACK_DAYS
from litellm.core.exporters.abstract_exporter import BaseOptions


class ListModelCostOptions(BaseOptions):
    lookback_days: int = DEFAULT_LOOKBACK_DAYS
