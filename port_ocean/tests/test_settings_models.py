"""Gates for an integration that declares a settings model.

These run over every migrated integration plus a fixture, because at the moment
this lands no integration is migrated: parametrising over the real ones alone
would collect nothing and pass by matching nothing, which is the hole the
per-integration CI matrix had.

The model is imported without the integration's dependencies, which is what lets
one process check all of them. That is only possible while a settings module
imports nothing but the framework, so the isolation rule below is a gate rather
than a convention.
"""

import ast
import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any

import pytest

from port_ocean.config.dynamic import IntegrationConfigModel, generate_configurations

REPO_ROOT = Path(__file__).parents[2]
INTEGRATIONS = REPO_ROOT / "integrations"
FIXTURE = Path(__file__).parent / "fixtures" / "migrated_integration"

ALLOWED_IMPORT_ROOTS = {"port_ocean"} | set(sys.stdlib_module_names)


def migrated_integrations() -> list[Path]:
    """Every integration whose integration.py names an IntegrationConfigClass.

    Read as text, the same way the CI matrix selected them, so an integration
    that declares a model but cannot be imported still has to answer for it.
    """
    paths = [
        integration_py.parent
        for integration_py in sorted(INTEGRATIONS.glob("*/integration.py"))
        if "IntegrationConfigClass" in integration_py.read_text(encoding="utf-8")
    ]
    return [*paths, FIXTURE]


def _load_settings_module(integration: Path) -> Any:
    """Load settings.py under a name of its own.

    Every integration's settings module is called ``settings``, so a plain
    import would bind one sys.modules key and hand every later integration the
    first one's module.
    """
    module_name = f"ocean_settings_{integration.name.replace('-', '_')}"
    module_spec = spec_from_file_location(module_name, integration / "settings.py")
    assert module_spec is not None and module_spec.loader is not None
    module = module_from_spec(module_spec)
    sys.modules[module_name] = module
    module_spec.loader.exec_module(module)
    return module


def _models_in(module: Any) -> list[type[IntegrationConfigModel]]:
    return [
        value
        for value in vars(module).values()
        if isinstance(value, type)
        and issubclass(value, IntegrationConfigModel)
        and value is not IntegrationConfigModel
    ]


@pytest.mark.parametrize("integration", migrated_integrations(), ids=lambda p: p.name)
def test_a_migrated_integration_has_a_settings_module(integration: Path) -> None:
    """The model cannot live in integration.py.

    load_module never registers that module, so the class it defines is new on
    every load and the instance Ocean parsed never matches it.
    """
    # Assert
    assert (
        integration / "settings.py"
    ).exists(), (
        f"{integration.name} declares an IntegrationConfigClass but has no settings.py"
    )


@pytest.mark.parametrize("integration", migrated_integrations(), ids=lambda p: p.name)
def test_a_settings_module_imports_only_the_framework(integration: Path) -> None:
    """Checked on the import statements, not by trying the import.

    An importorskip here would put back the pass-by-matching-nothing this file
    exists to remove: the first model written imported its integration's client
    package, which pulls in dependencies core does not have.
    """
    # Arrange
    tree = ast.parse((integration / "settings.py").read_text(encoding="utf-8"))

    # Act
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])

    # Assert
    assert roots <= ALLOWED_IMPORT_ROOTS, (
        f"{integration.name}/settings.py imports {sorted(roots - ALLOWED_IMPORT_ROOTS)}; "
        "a settings module may only import port_ocean and the standard library, or "
        "core cannot check it without installing the integration"
    )


@pytest.mark.parametrize("integration", migrated_integrations(), ids=lambda p: p.name)
def test_a_settings_module_declares_exactly_one_model(integration: Path) -> None:
    """A file holding a shared base and a concrete model compares the wrong one."""
    # Act
    models = _models_in(_load_settings_module(integration))

    # Assert
    assert len(models) == 1, f"{integration.name}: {[m.__name__ for m in models]}"


@pytest.mark.parametrize("integration", migrated_integrations(), ids=lambda p: p.name)
def test_the_model_regenerates_the_committed_array(integration: Path) -> None:
    # Arrange
    spec = json.loads((integration / ".port" / "spec.json").read_text(encoding="utf-8"))
    (model,) = _models_in(_load_settings_module(integration))

    # Act
    generated = generate_configurations(model)

    # Assert
    assert generated == spec.get("configurations", [])
