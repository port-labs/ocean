import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from port_ocean.context.ocean import PortOceanContext

REPO_ROOT = Path(__file__).parents[3]


class _Settings(BaseModel):
    gitlab_host: str = "https://gitlab.com"


class _OtherSettings(BaseModel):
    github_host: str = "https://github.com"


def _context(config: object) -> PortOceanContext:
    app = MagicMock()
    app.config.integration.config = config
    return PortOceanContext(app=app)


def test_settings_as_returns_the_instance_ocean_parsed() -> None:
    """Identity, not equality.

    integration_config dumps a fresh dict per call; this is the shared parsed
    instance, so a caller that mutates it mutates process-wide state.
    """
    # Arrange
    settings = _Settings()
    context = _context(settings)

    # Act
    resolved = context.settings_as(_Settings)

    # Assert
    assert resolved is settings


def test_settings_as_names_both_models_when_asked_for_the_wrong_one() -> None:
    """The reachable failure, and the one a cast would hide until runtime."""
    # Arrange
    context = _context(_Settings())

    # Act / Assert
    with pytest.raises(TypeError) as error:
        context.settings_as(_OtherSettings)

    assert "are _Settings, not _OtherSettings" in str(error.value)


def test_settings_as_names_the_type_when_the_config_is_a_raw_dict() -> None:
    """An integration with neither a model nor a spec.

    IntegrationSettings.config defaults to a dict and
    validate_integration_config returns early when no model resolves, so
    without this the first attribute access is an unexplained AttributeError.
    """
    # Arrange
    context = _context({"gitlab_host": "https://gitlab.com"})

    # Act / Assert
    with pytest.raises(TypeError) as error:
        context.settings_as(_Settings)

    assert "are dict, not _Settings" in str(error.value)


def test_a_typo_on_the_typed_settings_fails_mypy(tmp_path: Path) -> None:
    """The gate for the typing itself, which no runtime test can assert.

    Core mypy cannot see a call site in integrations/ (pyproject.toml excludes
    it), and until an integration is migrated there is no call site at all, so
    the annotation is checked here on a generated one.
    """
    # Arrange
    module = tmp_path / "call_site.py"
    module.write_text(
        "from pydantic import BaseModel\n"
        "\n"
        "from port_ocean.context.ocean import ocean\n"
        "\n"
        "\n"
        "class Settings(BaseModel):\n"
        "    gitlab_host: str\n"
        "\n"
        "\n"
        "def host() -> str:\n"
        "    return ocean.settings_as(Settings).gitlab_host\n"
        "\n"
        "\n"
        "def typo() -> str:\n"
        "    return ocean.settings_as(Settings).gitlab_hostt\n"
    )

    # Act
    mypy = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--no-incremental",
            "--no-error-summary",
            str(module),
        ],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env={**os.environ, "MYPYPATH": str(REPO_ROOT)},
    )

    # Assert
    assert mypy.returncode == 1, mypy.stdout or mypy.stderr
    assert mypy.stdout.count("error:") == 1, mypy.stdout
    assert '"Settings" has no attribute "gitlab_hostt"' in mypy.stdout
