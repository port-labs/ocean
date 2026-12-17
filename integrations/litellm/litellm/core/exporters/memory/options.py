from litellm.core.exporters.abstract_exporter import BaseOptions


class ListMemoryOptions(BaseOptions):
    include_value: bool = False
