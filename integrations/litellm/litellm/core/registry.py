from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from litellm.clients.client_factory import ClientType
from litellm.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from litellm.kinds import ObjectKind


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    build_options: Callable[[ResourceConfig], BaseOptions]
    client_type: ClientType = ClientType.HTTP
    incremental: bool = False
    enabled_when: Callable[[], bool] | None = None


KIND_REGISTRY: dict[ObjectKind, KindSpec] = {}
FALLBACK_SPEC: KindSpec | None = None


def resolve_spec(kind: str) -> KindSpec | None:
    if not ObjectKind.__members__:
        return FALLBACK_SPEC
    try:
        object_kind = ObjectKind(kind)
    except ValueError:
        return FALLBACK_SPEC
    return KIND_REGISTRY.get(object_kind, FALLBACK_SPEC)
