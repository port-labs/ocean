from pydantic.v1 import Field

from port_ocean.core.handlers.port_app_config.models import Selector

# Daily spend kinds read this many UTC days by default. The cap is the
# integration's own: it bounds the one response the aggregated route returns
# (the proxy itself caps the agent route at 400 days, not the user route).
DEFAULT_LOOKBACK_DAYS = 30
MAX_LOOKBACK_DAYS = 400


class LitellmAgentSelector(Selector):
    include_disabled: bool = Field(
        default=False,
        alias="includeDisabled",
        title="Include disabled agents",
        description=(
            "Also sync agents that are disabled on the proxy. "
            "The default mapping turns this on."
        ),
    )


class LitellmMcpServerSelector(Selector):
    pass


class LitellmSkillSelector(Selector):
    page_size: int = Field(
        default=1000,
        alias="pageSize",
        title="Page size",
        ge=1,
        le=10000,
        description=(
            "How many LiteLLM-hosted skills to request. The proxy cannot page this "
            "list, so every skill must fit in one page. If the proxy has this many "
            "skills or more, the sync stops instead of deleting the rest; raise it."
        ),
    )


class LitellmMemorySelector(Selector):
    include_value: bool = Field(
        default=False,
        alias="includeValue",
        title="Include memory value",
        description=(
            "Also sync each entry's value, the free-text context agents and users "
            "store in LiteLLM memory. It can hold sensitive content, so it is off "
            "by default and only the key, scope, metadata, and timestamps sync."
        ),
    )


class LitellmDailySpendSelector(Selector):
    """The lookback window of the kinds that read spend: model-cost, agent-usage, session."""

    lookback_days: int = Field(
        default=DEFAULT_LOOKBACK_DAYS,
        alias="lookbackDays",
        title="Lookback days",
        ge=1,
        le=MAX_LOOKBACK_DAYS,
        description=(
            "How many UTC days to sync, counting today. Each resync rewrites "
            "these days, and records for older days are deleted."
        ),
    )


class LitellmSessionSelector(LitellmDailySpendSelector):
    include_content: bool = Field(
        default=False,
        alias="includeContent",
        title="Include conversation content",
        description=(
            "Also sync the prompts and replies LiteLLM stored, with one API call per "
            "request. They can hold sensitive content. When this is on, all of it "
            "reaches Port even if the mapping leaves it out, so it is off by default."
        ),
    )
