from litellm.core.exporters.abstract_exporter import BaseOptions


class SingleAgentOptions(BaseOptions):
    agent_id: str


class ListAgentOptions(BaseOptions):
    include_disabled: bool = False
