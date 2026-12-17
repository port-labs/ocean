from jfrog.core.exporters.abstract_exporter import BaseOptions


class ListBuildOptions(BaseOptions):
    lookback_days: int = 90


class SingleBuildOptions(ListBuildOptions):
    name: str
    build_repo: str
