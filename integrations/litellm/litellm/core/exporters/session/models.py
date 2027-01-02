from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
)

from litellm.actions.a2a import A2AMessage, JsonRpcResponse
from litellm.core.exporters.model_cost.models import DailyActivityParams


class UserActivityParams(DailyActivityParams):
    user_id: str


class SpendLogParams(BaseModel):
    model: str
    start_date: str
    end_date: str
    page: int
    page_size: int


class SpendLogTextParams(BaseModel):
    request_id: str


class SpendLog(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    request_id: str
    session_id: str | None
    agent_id: str
    model_group: str | None
    status: str
    start_time: datetime = Field(alias="startTime")
    end_time: datetime = Field(alias="endTime")
    spend: NonNegativeFloat
    prompt_tokens: NonNegativeInt
    completion_tokens: NonNegativeInt


class SpendLogPage(BaseModel):
    data: list[SpendLog]


class StoredParams(BaseModel):
    message: A2AMessage = A2AMessage()


class StoredRequest(BaseModel):
    params: StoredParams = StoredParams()


class StoredText(BaseModel):
    proxy_server_request: object
    response: JsonRpcResponse


class SessionMessage(BaseModel):
    sent_at: datetime
    prompt: str | None = None
    reply: str | None = None
    state: str | None = None
