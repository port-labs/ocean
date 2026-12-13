import sys
from inspect import getmembers
from pathlib import Path
from typing import Any, NamedTuple

from loguru import logger
from pydantic import BaseModel

from port_ocean.config.dynamic import default_config_factory
from port_ocean.ocean import Ocean
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import get_integration_class, get_spec_file, load_module

_config_factory_cache: dict[str, type[BaseModel] | None] = {}


class LoadedIntegration(NamedTuple):
    """What an integration directory declares, and why it declares nothing.

    An integration class can be absent for three reasons: there is no
    integration.py, the module raised while importing, or it declares none.
    Building a settings model from the committed spec is only correct for the
    third, so the reason travels with the result instead of every caller
    inferring it from a bare ``None``.
    """

    integration_class: type[BaseIntegration] | None
    module_raised: bool


def _load_integration(path: str) -> LoadedIntegration:
    added_to_sys_path = path not in sys.path
    if added_to_sys_path:
        sys.path.append(path)
    try:
        return LoadedIntegration(get_integration_class(path), module_raised=False)
    except FileNotFoundError:
        logger.debug(
            f"No integration.py at {path}; the config model comes from the "
            "committed spec"
        )
        return LoadedIntegration(None, module_raised=False)
    except Exception:
        logger.opt(exception=True).warning(
            f"Could not load the integration class from {path}"
        )
        return LoadedIntegration(None, module_raised=True)
    finally:
        if added_to_sys_path and path in sys.path:
            sys.path.remove(path)


def _assert_model_belongs_to(model: type[BaseModel], path: str) -> None:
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
    loaded: LoadedIntegration | None = None,
) -> type[BaseModel] | None:
    """The settings model for the integration at *path*.

    Prefers the integration's own ``IntegrationConfigClass`` and falls back to a
    model built from the committed spec. Nothing else resolves this: every Ocean
    app is built through ``create_default_app``, which calls it, so a migrated
    integration is validated against the same model in production, under the
    validation harness and in unit tests.

    *loaded* is accepted so ``create_default_app`` can load the integration once
    and hand the result over rather than having it loaded twice per app.
    """
    cache_key = str(Path(path).resolve())
    if cache_key in _config_factory_cache:
        return _config_factory_cache[cache_key]

    if loaded is None:
        loaded = _load_integration(path)

    factory: type[BaseModel] | None = None
    integration_class = loaded.integration_class
    if integration_class is not None and integration_class.IntegrationConfigClass:
        factory = integration_class.IntegrationConfigClass
        _assert_model_belongs_to(factory, path)
    elif loaded.module_raised:
        raise TypeError(
            f"{path}/integration.py could not be imported -- the preceding warning "
            "says why. Its settings model cannot be read, and the committed spec is "
            "not a substitute for it: a spec-derived model parses every setting with "
            "whatever the spec declares, so an integration that declares its own "
            "would run on values it never wrote."
        )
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
    validate_settings: bool = True,
) -> Ocean:
    """Build the app for the integration at *path*.

    Everything after *path* is keyword-only. A positional second argument used
    to be a ``config_factory``; refusing them means an old call fails loudly
    instead of having a model class land in ``config_override``.

    *validate_settings* is for the callers that only push or delete defaults:
    they read nothing out of the integration's own settings, and resolving a
    model makes every required setting mandatory to run them. Resolving one
    here is new -- the only caller that used to get a model was
    ``load_ocean_app``, which built it itself -- so leaving it on for
    ``ocean defaults dock`` would start demanding a live token to apply
    blueprints.
    """
    loaded = _load_integration(path)
    return Ocean(
        integration_class=loaded.integration_class,
        config_factory=(
            resolve_config_factory(path, loaded) if validate_settings else None
        ),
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
