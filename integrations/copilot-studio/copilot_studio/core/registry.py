from dataclasses import dataclass
from typing import Any, Callable

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from copilot_studio.core.exporters.abstract_exporter import AbstractExporter
from copilot_studio.kinds import ObjectKind


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    build_options: Callable[[ResourceConfig], Any]
    get_client: Callable[[], Any]
    incremental: bool = False
    enabled_when: Callable[[], bool] | None = None


KIND_REGISTRY: dict[ObjectKind, KindSpec] = {}
FALLBACK_SPEC: KindSpec | None = None


def resolve_spec(kind: str) -> KindSpec | None:
    if kind in KIND_REGISTRY:
        return KIND_REGISTRY[ObjectKind(kind)]
    return FALLBACK_SPEC
