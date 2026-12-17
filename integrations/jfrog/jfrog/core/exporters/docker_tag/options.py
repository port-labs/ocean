from jfrog.core.exporters.abstract_exporter import BaseOptions


class ListDockerTagOptions(BaseOptions):
    include_remote_cache: bool = False
    repositories: list[str] | None = None


class SingleDockerTagOptions(BaseOptions):
    repo: str
    # The tag folder, `image/tag`.
    path: str
