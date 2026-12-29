from litellm.core.exporters.abstract_exporter import BaseOptions


class ListAgentOptions(BaseOptions):
    include_disabled: bool = False
