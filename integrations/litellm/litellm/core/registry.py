from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from litellm.core.exporters.abstract_exporter import AbstractExporter, BaseOptions


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    build_options: Callable[[ResourceConfig], BaseOptions]


# Keyed by ObjectKind members, which are strings, so a raw kind looks up directly.
KIND_REGISTRY: dict[str, KindSpec] = {}


def resolve_spec(kind: str) -> KindSpec | None:
    return KIND_REGISTRY.get(kind)
