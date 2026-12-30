"""Pydantic models for the agent management actions' inputs and responses."""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from litellm.actions.utils import default_when_none

# A JSON object the proxy may send as null.
_Object = Annotated[dict[str, Any], default_when_none({})]


class AgentConfigInput(BaseModel):
    """The AgentConfig fields the `config` input of create_agent and update_agent may set.

    The actions use the integration's key, often the master key, so anyone
    allowed to run them acts with that key. Fields that grant access or carry
    credentials are left to a LiteLLM admin: object_permission (MCP servers go
    through the mcpServers input, which checks each one), access_group_ids,
    static_headers, extra_headers, identity, and kill_switch.
    """

    model_config = ConfigDict(extra="forbid")

    litellm_params: dict[str, Any] | None = None
    agent_card_params: dict[str, Any] | None = None
    execution_mode: str | None = None
    enabled: bool | None = None
    tpm_limit: int | None = None
    rpm_limit: int | None = None
    session_tpm_limit: int | None = None
    session_rpm_limit: int | None = None

    @model_validator(mode="before")
    @classmethod
    def _reject_other_fields(cls, data: Any) -> Any:
        # Named here, rather than by `extra="forbid"` alone, so the message
        # says where MCP servers and access settings go instead.
        if isinstance(data, dict):
            other = sorted(key for key in data if key not in cls.model_fields)
            if other:
                raise PydanticCustomError(
                    "config_field",
                    "config cannot set {fields}. It accepts {allowed}. Use the "
                    "name, url, description, and mcpServers inputs for those "
                    "settings, and change access or credentials in LiteLLM.",
                    {
                        "fields": ", ".join(other),
                        "allowed": ", ".join(sorted(cls.model_fields)),
                    },
                )
        return data

    @field_validator("enabled", "execution_mode")
    @classmethod
    def _not_null(cls, value: Any) -> Any:
        # The proxy stores `enabled: null` as false, which would quietly turn
        # the agent off. Leave a field out to keep its current value.
        if value is None:
            raise PydanticCustomError(
                "config_null", "must be set to a value, or left out of config"
            )
        return value

    def fields(self) -> dict[str, Any]:
        """The fields the run set, as the proxy expects them."""
        return self.model_dump(exclude_unset=True)


AgentConfig = Annotated[AgentConfigInput, default_when_none({})]


class ObjectPermission(BaseModel):
    # Other permission fields are kept for the catalog, which redacts them.
    model_config = ConfigDict(extra="allow")

    mcp_servers: Annotated[list[str], default_when_none([])] = []


class AgentWriteBody(AgentConfigInput):
    """The body of `POST /v1/agents` and `PATCH /v1/agents/{agent_id}`.

    AgentConfig on 1.113.1: the config fields, plus the name and MCP servers
    the action sets from its own inputs. Only the fields set are sent, so a
    patch leaves the others as they are.
    """

    agent_name: str | None = None
    object_permission: ObjectPermission | None = None


class LiteLLMAgentDetail(BaseModel):
    """An agent as GET, POST, and PATCH on /v1/agents return it.

    Fields not named here, such as the rate limits, are kept so the agent can
    be written to the catalog as the resync writes it.
    """

    model_config = ConfigDict(extra="allow")

    agent_id: str = Field(min_length=1)
    agent_name: str | None = None
    agent_card_params: _Object = {}
    litellm_params: _Object = {}
    object_permission: ObjectPermission | None = None
    enabled: bool | None = None

    @property
    def mcp_servers(self) -> list[str]:
        return self.object_permission.mcp_servers if self.object_permission else []
