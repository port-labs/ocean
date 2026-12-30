from datetime import date

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, NonNegativeInt


class DailyActivityParams(BaseModel):
    """Query of GET /user/daily/activity/aggregated (LiteLLM 1.113.1 and 1.114.2)."""

    start_date: date
    end_date: date
    # Per-user rows (with emails) and per-key rows are not read, so the proxy
    # is asked not to build them.
    include_entity_breakdown: bool = False
    api_key_limit: int = 1


class SpendMetrics(BaseModel):
    """The spend and usage totals of one day, or of one model group on that day.

    Only the totals the catalog shows are read. A metric the proxy leaves out
    counts as zero, as it does in the proxy's own UI.
    """

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    spend: NonNegativeFloat = 0.0
    prompt_tokens: NonNegativeInt = 0
    completion_tokens: NonNegativeInt = 0
    total_tokens: NonNegativeInt = 0
    cache_read_input_tokens: NonNegativeInt = 0
    cache_creation_input_tokens: NonNegativeInt = 0
    api_requests: NonNegativeInt = 0
    successful_requests: NonNegativeInt = 0
    failed_requests: NonNegativeInt = 0


class BreakdownEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    metrics: SpendMetrics


class DailyBreakdown(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model_groups: dict[str, BreakdownEntry] = Field(default_factory=dict)


class DailyActivity(BaseModel):
    model_config = ConfigDict(extra="ignore")

    date: date
    # The day's totals, across model groups and the calls left out of them.
    metrics: SpendMetrics = Field(default_factory=SpendMetrics)
    breakdown: DailyBreakdown = Field(default_factory=DailyBreakdown)

    @property
    def entries(self) -> dict[str, BreakdownEntry]:
        return self.breakdown.model_groups


class DailySpendMetadata(BaseModel):
    model_config = ConfigDict(extra="ignore")

    has_more: bool = False


class DailyActivityResponse(BaseModel):
    """GET /user/daily/activity/aggregated: one result per day with activity."""

    model_config = ConfigDict(extra="ignore")

    results: list[DailyActivity]
    metadata: DailySpendMetadata = Field(default_factory=DailySpendMetadata)
