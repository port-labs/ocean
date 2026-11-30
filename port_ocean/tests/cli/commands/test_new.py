"""Unit tests for the new CLI command."""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from port_ocean.cli.commands.new import new

FLAGS = [
    "--public",
    "-n",
    "acme-cloud",
    "-d",
    "Acme Cloud integration for Port Ocean",
    "-f",
    "Jane Doe",
    "-e",
    "jane@example.com",
]


@pytest.fixture
def mock_cookiecutter(tmp_path: Path) -> Iterator[MagicMock]:
    with patch(
        "port_ocean.cli.commands.new.cookiecutter",
        return_value=str(tmp_path / "acme-cloud"),
    ) as mock:
        yield mock


@pytest.fixture
def mock_vscode() -> Iterator[MagicMock]:
    with patch("port_ocean.cli.commands.new.add_vscode_configuration") as mock:
        yield mock


def test_name_flag_generates_without_prompts(
    mock_cookiecutter: MagicMock, mock_vscode: MagicMock, tmp_path: Path
) -> None:
    # Act
    result = CliRunner().invoke(new, [str(tmp_path), *FLAGS, "--us-region"], env={})

    # Assert
    assert result.exit_code == 0, result.output
    kwargs = mock_cookiecutter.call_args.kwargs
    assert kwargs["no_input"] is True
    assert kwargs["extra_context"] == {
        "integration_name": "acme-cloud",
        "integration_short_description": "Acme Cloud integration for Port Ocean",
        "full_name": "Jane Doe",
        "email": "jane@example.com",
        "is_us_region": True,
        "is_private_integration": False,
        "port_client_id": "",
        "port_client_secret": "",
    }


def test_non_interactive_uses_temp_replay_dir_and_skips_vscode(
    mock_cookiecutter: MagicMock, mock_vscode: MagicMock, tmp_path: Path
) -> None:
    # Act
    result = CliRunner().invoke(new, [str(tmp_path), *FLAGS], env={})

    # Assert
    assert result.exit_code == 0, result.output
    replay_dir = mock_cookiecutter.call_args.kwargs["default_config"]["replay_dir"]
    assert not replay_dir.startswith(str(Path.home()))
    assert not Path(replay_dir).exists()
    mock_vscode.assert_not_called()


def test_vscode_flag_adds_launch_entry_without_prompts(
    mock_cookiecutter: MagicMock, mock_vscode: MagicMock, tmp_path: Path
) -> None:
    # Act
    result = CliRunner().invoke(new, [str(tmp_path), *FLAGS, "--vscode"], env={})

    # Assert
    assert result.exit_code == 0, result.output
    mock_vscode.assert_called_once()


def test_credentials_are_read_from_env_vars(
    mock_cookiecutter: MagicMock, mock_vscode: MagicMock, tmp_path: Path
) -> None:
    # Act
    result = CliRunner().invoke(
        new,
        [str(tmp_path), *FLAGS],
        env={"PORT_CLIENT_ID": "client-id", "PORT_CLIENT_SECRET": "client-secret"},
    )

    # Assert
    assert result.exit_code == 0, result.output
    extra_context = mock_cookiecutter.call_args.kwargs["extra_context"]
    assert extra_context["port_client_id"] == "client-id"
    assert extra_context["port_client_secret"] == "client-secret"


def test_existing_target_directory_fails_before_generation(
    mock_cookiecutter: MagicMock, tmp_path: Path
) -> None:
    # Arrange
    (tmp_path / "acme-cloud").mkdir()

    # Act
    result = CliRunner().invoke(new, [str(tmp_path), *FLAGS], env={})

    # Assert
    assert result.exit_code == 2
    assert "already exists" in result.output
    mock_cookiecutter.assert_not_called()


def test_slug_flag_is_used_for_existing_directory_check(
    mock_cookiecutter: MagicMock, tmp_path: Path
) -> None:
    # Arrange
    (tmp_path / "acme").mkdir()

    # Act
    result = CliRunner().invoke(new, [str(tmp_path), *FLAGS, "-s", "acme"], env={})

    # Assert
    assert result.exit_code == 2
    mock_cookiecutter.assert_not_called()


def test_missing_name_without_terminal_fails_fast(
    mock_cookiecutter: MagicMock, tmp_path: Path
) -> None:
    # Act
    with patch("port_ocean.cli.commands.new.stdin_is_tty", return_value=False):
        result = CliRunner().invoke(new, [str(tmp_path)], env={})

    # Assert
    assert result.exit_code == 2
    assert "-n/--name" in result.output
    mock_cookiecutter.assert_not_called()


def test_without_name_prompts_with_flags_as_defaults(
    mock_cookiecutter: MagicMock, mock_vscode: MagicMock, tmp_path: Path
) -> None:
    # Act
    with patch("port_ocean.cli.commands.new.stdin_is_tty", return_value=True):
        result = CliRunner().invoke(
            new, [str(tmp_path), "--public", "-f", "Jane Doe"], env={}
        )

    # Assert
    assert result.exit_code == 0, result.output
    kwargs = mock_cookiecutter.call_args.kwargs
    assert "no_input" not in kwargs
    assert "default_config" not in kwargs
    assert kwargs["extra_context"] == {
        "full_name": "Jane Doe",
        "is_private_integration": False,
    }
    mock_vscode.assert_called_once()


def test_generates_real_integration_without_prompts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    output = tmp_path / "integrations"
    output.mkdir()

    # Act
    result = CliRunner().invoke(new, [str(output), *FLAGS], env={})

    # Assert
    assert result.exit_code == 0, result.output
    integration = output / "acme-cloud"
    pyproject = (integration / "pyproject.toml").read_text()
    assert 'name = "acme-cloud"' in pyproject
    assert 'authors = ["Jane Doe <jane@example.com>"]' in pyproject
    assert (integration / "Makefile").is_symlink()
    assert not (home / ".cookiecutter_replay").exists()
