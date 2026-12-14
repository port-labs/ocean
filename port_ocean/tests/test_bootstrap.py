"""Gates for resolving an integration's settings model.

Production, the validation harness and unit tests must resolve the same model.
The property that guarantees it is that `create_default_app` takes no config
factory, so no caller can supply a different one.
"""

import inspect
import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from pydantic import BaseModel

from port_ocean.bootstrap import create_default_app
from port_ocean.integration_settings import resolve as settings_resolve
from port_ocean.integration_settings.resolve import (
    _assert_model_belongs_to,
    resolve_settings_model,
)
from port_ocean.utils.misc import load_module
from port_ocean.config.dynamic import (
    IntegrationSettingsModel,
    NoTrailingSlashUrl,
    config_field,
)

SPEC = {
    "configurations": [
        {
            "name": "gitlabHost",
            "description": "d",
            "type": "url",
            "required": False,
            "default": "https://gitlab.com",
        }
    ]
}


class _Config(IntegrationSettingsModel):
    gitlab_host: NoTrailingSlashUrl = config_field(
        name="gitlabHost",
        required=False,
        description="d",
        default="https://gitlab.com",
    )


@pytest.fixture(autouse=True)
def _clear_resolver_cache() -> Any:
    settings_resolve._settings_model_cache.clear()
    yield
    settings_resolve._settings_model_cache.clear()


def _integration(tmp_path: Path, integration_py: str | None = "") -> str:
    """A migrated integration has an integration.py, and resolution now checks.

    *integration_py* is None for the unmigrated case that has no module at all.
    """
    spec_path = tmp_path / ".port" / "spec.json"
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(json.dumps(SPEC, indent=2) + "\n")
    if integration_py is not None:
        (tmp_path / "integration.py").write_text(integration_py)
    return str(tmp_path)


def _model_beside(path: str, class_name: str = "Config") -> Any:
    """Write and load a settings.py next to the integration.

    A model defined in this test module belongs to this test module, which is
    exactly what `resolve_settings_model` now rejects, so the fixtures build the
    real shape instead of a stand-in.
    """
    source = (
        "from port_ocean.config.dynamic import (\n"
        "    IntegrationSettingsModel,\n"
        "    NoTrailingSlashUrl,\n"
        "    config_field,\n"
        ")\n\n\n"
        f"class {class_name}(IntegrationSettingsModel):\n"
        "    gitlab_host: NoTrailingSlashUrl = config_field(\n"
        "        name='gitlabHost',\n"
        "        required=False,\n"
        "        description='d',\n"
        "        default='https://gitlab.com',\n"
        "    )\n"
    )
    settings_path = Path(path) / "settings.py"
    settings_path.write_text(source)
    module_spec = spec_from_file_location(
        f"ocean_settings_{Path(path).name}", settings_path
    )
    assert module_spec is not None and module_spec.loader is not None
    module = module_from_spec(module_spec)
    sys.modules[module_spec.name] = module
    module_spec.loader.exec_module(module)
    return getattr(module, class_name)


def _resolve(path: str, config_class: Any) -> Any:
    integration_class = type("Integration", (), {"SettingsModel": config_class})
    with patch(
        "port_ocean.integration_settings.resolve.get_integration_class",
        return_value=integration_class,
    ):
        return resolve_settings_model(path)


def test_no_caller_can_supply_a_config_factory() -> None:
    """The structural guarantee: there is no parameter to disagree through."""
    # Act
    parameters = inspect.signature(create_default_app).parameters

    # Assert
    assert "config_factory" not in parameters
    assert list(parameters) == ["path", "config_override", "validate_settings"]


def test_the_defaults_commands_resolve_no_settings_model(tmp_path: Path) -> None:
    """`ocean defaults dock` and `clean` push and delete defaults, nothing else.

    Resolving a model here is new: on main the only caller that got one was
    `load_ocean_app`, which built it itself, so these two validated no
    integration settings. A required setting would otherwise have to be in the
    environment to apply a blueprint.
    """
    # Arrange
    path = _integration(tmp_path)
    built: list[Any] = []

    def _record(**kwargs: Any) -> Any:
        built.append(kwargs["config_factory"])
        return None

    # Act
    with patch("port_ocean.bootstrap.Ocean", _record):
        create_default_app(path, validate_settings=False)
        create_default_app(path)

    # Assert
    assert built[0] is None, "opting out still resolved a model"
    assert built[1] is not None, "the default stopped resolving a model"


def test_config_override_cannot_be_passed_positionally() -> None:
    """The parameter that used to be config_factory is now keyword-only.

    An old `create_default_app(path, some_factory)` would otherwise put a model
    class into config_override and carry on.
    """
    # Act
    parameters = inspect.signature(create_default_app).parameters

    # Assert
    assert parameters["config_override"].kind is inspect.Parameter.KEYWORD_ONLY
    with pytest.raises(TypeError, match="positional argument"):
        create_default_app(".", {})  # type: ignore[misc]


def test_resolve_prefers_the_integration_config_class(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path)
    declared = _model_beside(path)

    # Act
    factory = _resolve(path, declared)

    # Assert
    assert factory is declared


def test_a_model_from_another_integration_is_rejected(tmp_path: Path) -> None:
    """Every settings.py is the module `settings`, so the second import wins.

    Measured: with two migrated integrations in one process, the second
    `from settings import <Model>` returns the first one's module. Nothing about
    the class says so -- its __module__ is "settings" either way -- so the check
    is where the module's file lives.
    """
    # Arrange
    alpha = _integration(tmp_path / "alpha")
    beta = _integration(tmp_path / "beta")
    alphas_model = _model_beside(alpha)

    # Act / Assert
    with pytest.raises(TypeError, match="not beside it"):
        _resolve(beta, alphas_model)


def test_a_model_defined_in_integration_py_is_rejected(tmp_path: Path) -> None:
    """load_module never registers the module, so the class is new every load."""
    # Arrange
    path = _integration(tmp_path)
    Path(path, "integration.py").write_text(
        "from port_ocean.config.dynamic import IntegrationSettingsModel, config_field\n"
        "\n\n"
        "class Inline(IntegrationSettingsModel):\n"
        "    gitlab_host: str = config_field(\n"
        "        name='gitlabHost', required=False, description='d', default='x'\n"
        "    )\n"
    )
    inline = load_module(str(Path(path, "integration.py"))).Inline
    assert inline.__module__ == "module.name"

    # Act / Assert
    with pytest.raises(TypeError, match="not beside it"):
        _resolve(path, inline)


def test_resolve_falls_back_to_the_committed_spec_when_unmigrated(
    tmp_path: Path,
) -> None:
    # Arrange / Act
    factory = _resolve(_integration(tmp_path), None)

    # Assert
    assert factory is not None and factory.__name__ == "Config"
    assert "gitlab_host" in factory.model_fields


def test_a_module_raising_FileNotFoundError_is_fatal_too(tmp_path: Path) -> None:
    """Absence is a filesystem question, not an exception type.

    Catching FileNotFoundError from the import sent a present integration.py
    that opens a missing file to the spec fallback, silently.
    """
    # Arrange
    path = _integration(tmp_path)
    Path(path, "integration.py").write_text('open("definitely-missing.json")\n')

    # Act / Assert
    with pytest.raises(TypeError, match="could not be imported"):
        resolve_settings_model(path)


def test_the_model_location_error_names_a_real_origin(tmp_path: Path) -> None:
    """load_module calls every integration.py "module.name" and registers none,
    so falling back to __module__ printed a name that locates nothing."""
    # Arrange
    path = _integration(tmp_path)

    class Config(BaseModel):
        pass

    Config.__module__ = "module.name"

    # Act / Assert
    with pytest.raises(TypeError) as raised:
        _assert_model_belongs_to(Config, path)
    assert "module.name" not in str(raised.value)
    assert "integration.py" in str(raised.value)


def test_an_integration_module_that_raises_is_fatal(tmp_path: Path) -> None:
    """The spec is not a substitute for a model the integration declares.

    The loader used to answer "nothing here" for a module that raised, which is
    indistinguishable from an integration that declares no model, so the app
    booted on a spec-derived model and every settings_as call raised inside a
    handler instead.
    """
    # Arrange
    path = _integration(tmp_path)

    # Act / Assert
    with patch(
        "port_ocean.integration_settings.resolve.get_integration_class",
        side_effect=ImportError("boom"),
    ):
        with pytest.raises(TypeError, match="could not be imported"):
            resolve_settings_model(path)


def test_an_integration_with_no_module_still_falls_back(tmp_path: Path) -> None:
    """A directory with a spec and no integration.py is simply unmigrated.

    Absence is the file not being there, not an exception: a FileNotFoundError
    raised by a present module means something else entirely.
    """
    # Arrange
    path = _integration(tmp_path, integration_py=None)

    # Act
    factory = resolve_settings_model(path)

    # Assert
    assert factory is not None and "gitlab_host" in factory.model_fields


def test_resolve_is_cached_so_a_model_is_never_built_twice(tmp_path: Path) -> None:
    """Registering a dynamic model's validators twice in one process raises."""
    # Arrange
    path = _integration(tmp_path)

    # Act
    with patch(
        "port_ocean.integration_settings.resolve.get_integration_class",
        return_value=None,
    ):
        first = resolve_settings_model(path)
        second = resolve_settings_model(path)

    # Assert
    assert first is second


def test_the_typed_model_and_the_spec_derived_one_are_not_interchangeable(
    tmp_path: Path,
) -> None:
    """Why resolution has to happen in exactly one place.

    Both accept the same input here, which is what parity means. The point is
    that they are different objects built from different sources, so two
    resolution sites could pick differently and nothing would fail loudly.
    """
    # Arrange
    path = _integration(tmp_path)
    typed = _resolve(path, _model_beside(path))
    settings_resolve._settings_model_cache.clear()
    spec_derived = _resolve(path, None)

    # Act
    typed_value = typed(gitlab_host="https://gitlab.example.com/").gitlab_host
    spec_value = spec_derived(gitlab_host="https://gitlab.example.com/").gitlab_host

    # Assert
    assert typed is not spec_derived
    assert typed_value == spec_value == "https://gitlab.example.com"


def test_resolution_loads_an_integration_that_imports_a_sibling_module(
    tmp_path: Path,
) -> None:
    """integration.py imports siblings by bare name, from a path, not a package.

    Five integrations import `kinds` and three import `utils` this way, and
    get_integration_class only puts "." on sys.path. Without the resolver adding
    the integration path, the import fails, the fallback logs a warning, and a
    migrated integration silently validates against the spec-derived model
    instead of its own -- in the validation harness but not in production.
    """
    # Arrange
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text(json.dumps(SPEC, indent=2) + "\n")
    (tmp_path / "settings.py").write_text(
        "from port_ocean.config.dynamic import (\n"
        "    IntegrationSettingsModel,\n"
        "    NoTrailingSlashUrl,\n"
        "    config_field,\n"
        ")\n\n\n"
        "class SiblingConfig(IntegrationSettingsModel):\n"
        "    gitlab_host: NoTrailingSlashUrl = config_field(\n"
        '        name="gitlabHost",\n'
        "        \n"
        "        required=False,\n"
        '        description="d",\n'
        '        default="https://gitlab.com",\n'
        "    )\n"
    )
    (tmp_path / "integration.py").write_text(
        "from settings import SiblingConfig\n\n"
        "from port_ocean.core.integrations.base import BaseIntegration\n\n\n"
        "class SiblingIntegration(BaseIntegration):\n"
        "    SettingsModel = SiblingConfig\n"
    )

    # Act: resolved by path, with the cwd elsewhere, as the harness does
    factory = resolve_settings_model(str(tmp_path))

    # Assert
    assert factory is not None
    assert factory.__name__ == "SiblingConfig", (
        "resolution fell back to the spec-derived model, so the harness and "
        "production would validate against different models"
    )
