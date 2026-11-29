import pytest

from port_ocean.config.settings import IntegrationConfiguration


def _set_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OCEAN__PORT__CLIENT_ID", "test-client-id")
    monkeypatch.setenv("OCEAN__PORT__CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("OCEAN__INTEGRATION__TYPE", "test")
    monkeypatch.setenv("OCEAN__INTEGRATION__IDENTIFIER", "test-id")


def test_system_mapping_defaults_to_false(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_required_env(monkeypatch)

    config = IntegrationConfiguration()

    assert config.system_mapping is False


def test_system_mapping_reads_ocean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_required_env(monkeypatch)
    monkeypatch.setenv("OCEAN__SYSTEM_MAPPING", "true")

    config = IntegrationConfiguration()

    assert config.system_mapping is True
