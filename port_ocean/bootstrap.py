from inspect import getmembers
from pathlib import Path
from typing import Any

from port_ocean.integration_settings.resolve import (
    load_integration,
    resolve_settings_model,
)
from port_ocean.ocean import Ocean
from port_ocean.utils.misc import load_module


def create_default_app(
    path: str,
    *,
    config_override: dict[str, Any] | None = None,
    validate_settings: bool = True,
) -> Ocean:
    """Build the app for the integration at *path*.

    Keyword-only after *path*, so an old positional ``config_factory`` fails
    loudly. ``validate_settings=False`` skips resolving the settings model, for
    callers that do not read them.
    """
    loaded = load_integration(path)
    return Ocean(
        integration_class=loaded.integration_class,
        config_factory=(
            resolve_settings_model(path, loaded) if validate_settings else None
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
