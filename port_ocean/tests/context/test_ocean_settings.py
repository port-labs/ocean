from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from port_ocean.context.ocean import PortOceanContext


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
