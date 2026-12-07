from dataclasses import dataclass
from typing import Any, Callable

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from copilot_studio.clients.client_type import ClientType
from copilot_studio.core.exporters.abstract_exporter import AbstractExporter
from copilot_studio.kinds import ObjectKind


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    build_options: Callable[[ResourceConfig], Any]
    client_type: ClientType = ClientType.HTTP
    incremental: bool = False
    enabled_when: Callable[[], bool] | None = None
    live_events: Any | None = None


KIND_REGISTRY: dict[ObjectKind, KindSpec] = {}


def resolve_spec(kind: str) -> KindSpec | None:
    try:
        return KIND_REGISTRY.get(ObjectKind(kind))
    except ValueError:
        return None
