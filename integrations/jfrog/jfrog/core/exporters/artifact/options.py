from jfrog.core.exporters.abstract_exporter import BaseOptions


class ListArtifactOptions(BaseOptions):
    modified_since_days: int = 30
    repositories: list[str] | None = None


class SingleArtifactOptions(BaseOptions):
    repo: str
    # The folder in the repository; "." for the root.
    path: str
    name: str
