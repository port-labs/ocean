import sys
from inspect import getmembers
from pathlib import Path
from typing import Type, Any, Dict

from loguru import logger
from pydantic import BaseModel

from port_ocean.config.dynamic import default_config_factory
from port_ocean.ocean import Ocean
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import get_integration_class, get_spec_file, load_module

_config_factory_cache: Dict[str, Type[BaseModel] | None] = {}


def _load_integration_class(path: str) -> Type["BaseIntegration"] | None:
    added_to_sys_path = path not in sys.path
    if added_to_sys_path:
        sys.path.append(path)
    try:
        return get_integration_class(path)
    except FileNotFoundError:
        return None
    except Exception:
        logger.opt(exception=True).warning(
            f"Could not load the integration class from {path}, falling back to the "
            "committed spec for the config model"
        )
        return None
    finally:
        if added_to_sys_path and path in sys.path:
            sys.path.remove(path)


def resolve_config_factory(path: str) -> Type[BaseModel] | None:
    """The settings model for the integration at *path*.

    Prefers the integration's own ``IntegrationConfigClass`` and falls back to a
    model built from the committed spec. Nothing else resolves this: every Ocean
    app is built through ``create_default_app``, which calls it, so a migrated
    integration is validated against the same model in production, under the
    validation harness and in unit tests.
    """
    cache_key = str(Path(path).resolve())
    if cache_key in _config_factory_cache:
        return _config_factory_cache[cache_key]

    integration_class = _load_integration_class(path)
    factory: Type[BaseModel] | None = None
    if integration_class is not None and integration_class.IntegrationConfigClass:
        factory = integration_class.IntegrationConfigClass
    else:
        spec = get_spec_file(Path(path))
        if spec:
            factory = default_config_factory(spec.get("configurations", []))

    _config_factory_cache[cache_key] = factory
    return factory


def create_default_app(
    path: str,
    config_override: Dict[str, Any] | None = None,
) -> Ocean:

    return Ocean(
        integration_class=_load_integration_class(path),
        config_factory=resolve_config_factory(path),
        config_override=config_override,
    )


def load_ocean_app(
    path: str = ".",
    config_override: Dict[str, Any] | None = None,
) -> Ocean:
    """Load an integration's configured Ocean app without starting its runtime."""
    default_app = create_default_app(path, config_override)

    app_module = load_module(str(Path(path) / "main.py"))
    return {name: item for name, item in getmembers(app_module)}.get("app", default_app)
