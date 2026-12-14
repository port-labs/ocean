from pydantic.v1 import Field

from port_ocean.core.handlers.port_app_config.models import Selector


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
