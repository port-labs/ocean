import sys
from inspect import getmembers
from pathlib import Path
from typing import Any, Type

from loguru import logger
from pydantic import BaseModel

from port_ocean.config.dynamic import default_config_factory
from port_ocean.ocean import Ocean
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import get_integration_class, get_spec_file, load_module

_config_factory_cache: dict[str, Type[BaseModel] | None] = {}


class _NotLoaded:
    """The caller has not loaded the integration class.

    Distinct from ``None``, which means it was loaded and there was nothing to
    load: without the distinction, a caller handing over a genuine ``None``
    makes ``resolve_config_factory`` execute a failing integration.py a second
    time and log its warning twice.
    """


_NOT_LOADED = _NotLoaded()


def _integration_class_or_none(path: str) -> Type[BaseIntegration] | None:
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


def _assert_model_belongs_to(model: Type[BaseModel], path: str) -> None:
    """The model must come from a module sitting next to this integration.

    Every integration's settings module is called ``settings``, so the second
    one to run ``from settings import <Model>`` in a process gets the first
    one's module back. A model defined in ``integration.py`` is worse:
    ``load_module`` never registers it, so it is a fresh class on every load and
    ``settings_as`` can never match it.
    """
    module = sys.modules.get(model.__module__)
    source = getattr(module, "__file__", "") if module else ""
    if source and Path(source).resolve().parent == Path(path).resolve():
        return

    raise TypeError(
        f"{model.__name__} is the IntegrationConfigClass for {path}, but it was "
        f"defined in {source or model.__module__}, not beside it. Declare the model "
        f"in {path}/settings.py and import it from there: a model defined in "
        "integration.py is reloaded as a different class, and a model imported from "
        "another integration's settings.py belongs to that integration."
    )


def resolve_config_factory(
    path: str,
    integration_class: Type[BaseIntegration] | None | _NotLoaded = _NOT_LOADED,
) -> Type[BaseModel] | None:
    """The settings model for the integration at *path*.

    Prefers the integration's own ``IntegrationConfigClass`` and falls back to a
    model built from the committed spec. Nothing else resolves this: every Ocean
    app is built through ``create_default_app``, which calls it, so a migrated
    integration is validated against the same model in production, under the
    validation harness and in unit tests.

    *integration_class* is accepted so ``create_default_app`` can load it once
    and hand it over rather than having it loaded twice per app.
    """
    cache_key = str(Path(path).resolve())
    if cache_key in _config_factory_cache:
        return _config_factory_cache[cache_key]

    if isinstance(integration_class, _NotLoaded):
        integration_class = _integration_class_or_none(path)
    factory: Type[BaseModel] | None = None
    if integration_class is not None and integration_class.IntegrationConfigClass:
        factory = integration_class.IntegrationConfigClass
        _assert_model_belongs_to(factory, path)
    else:
        spec = get_spec_file(Path(path))
        if spec:
            factory = default_config_factory(spec.get("configurations", []))

    _config_factory_cache[cache_key] = factory
    return factory


def create_default_app(
    path: str,
    *,
    config_override: dict[str, Any] | None = None,
) -> Ocean:
    """Build the app for the integration at *path*.

    Keyword-only after *path*: this used to take a ``config_factory``, and a
    caller still passing one positionally would otherwise have it land silently
    in ``config_override``.
    """
    integration_class = _integration_class_or_none(path)
    return Ocean(
        integration_class=integration_class,
        config_factory=resolve_config_factory(path, integration_class),
        config_override=config_override,
    )


def load_ocean_app(
    path: str = ".",
    config_override: dict[str, Any] | None = None,
) -> Ocean:
    """Load an integration's configured Ocean app without starting its runtime."""
    default_app = create_default_app(path, config_override=config_override)

    app_module = load_module(str(Path(path) / "main.py"))
    return {name: item for name, item in getmembers(app_module)}.get("app", default_app)
