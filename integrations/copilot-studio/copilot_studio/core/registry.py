from dataclasses import dataclass
from typing import Any, Callable

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from copilot_studio.core.exporters.abstract_exporter import AbstractExporter


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    build_options: Callable[[ResourceConfig], Any]
    get_client: Callable[[], Any]
    enabled_when: Callable[[], bool] | None = None


KIND_REGISTRY: dict[str, KindSpec] = {}


def resolve_spec(kind: str) -> KindSpec | None:
    return KIND_REGISTRY.get(kind)
