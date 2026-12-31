from jfrog.core.exporters.abstract_exporter import BaseOptions


class SingleProjectOptions(BaseOptions):
    project_key: str


class ListProjectOptions(BaseOptions):
    pass
