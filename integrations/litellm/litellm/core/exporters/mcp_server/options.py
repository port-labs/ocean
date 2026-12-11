from litellm.core.exporters.abstract_exporter import BaseOptions


class SingleMcpServerOptions(BaseOptions):
    server_id: str


class ListMcpServerOptions(BaseOptions):
    pass
