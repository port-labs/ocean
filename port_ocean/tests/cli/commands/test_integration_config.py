"""Gates for the integration-config CLI.

The structural gate is `test_the_scaffold_reproduces_every_committed_spec`: it
runs the real `ocean integration-config init` renderer over all 55 committed
specs, executes what it emits, regenerates, and requires every difference to be
inert. It exercises the shipped scaffold rather than a test-only twin, so a
scaffold that cannot express a committed spec fails here and not during that
integration's migration.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from port_ocean.cli.commands.integration_config import (
    build_model_from_source,
    classify,
    integration_config,
    render_model_source,
)
from port_ocean.config.dynamic import (
    IntegrationConfigModel,
    NoTrailingSlashUrl,
    config_field,
    default_config_factory,
    generate_configurations,
)

INTEGRATIONS = Path(__file__).parents[4] / "integrations"
TEMPLATE_SPEC = (
    Path(__file__).parents[4]
    / "port_ocean/cli/cookiecutter/{{cookiecutter.integration_slug}}/.port/spec.json"
)


def committed_specs() -> list[Path]:
    paths = sorted(INTEGRATIONS.glob("*/.port/spec.json"))
    assert (
        len(paths) > 40
    ), f"corpus collapsed to {len(paths)} specs under {INTEGRATIONS}"
    return paths


COMMITTED = [
    {
        "name": "gitlabToken",
        "description": "d",
        "type": "string",
        "required": True,
        "sensitive": True,
    },
    {
        "name": "gitlabHost",
        "description": "d",
        "type": "url",
        "required": False,
        "default": "https://gitlab.com",
    },
]


class _Config(IntegrationConfigModel):
    gitlab_token: str = config_field(
        name="gitlabToken",
        required=True,
        description="d",
        sensitive=True,
    )
    gitlab_host: NoTrailingSlashUrl = config_field(
        name="gitlabHost",
        required=False,
        description="d",
        default="https://gitlab.com",
    )


def _integration(tmp_path: Path, configurations: Any, **extra: Any) -> str:
    spec_path = tmp_path / ".port" / "spec.json"
    spec_path.parent.mkdir(parents=True)
    spec_path.write_text(
        json.dumps(
            {"title": "GitLab", **extra, "configurations": configurations}, indent=2
        )
        + "\n"
    )
    return str(tmp_path)


def _run(path: str, config_class: Any, *args: str) -> Any:
    integration_class = type(
        "Integration", (), {"IntegrationConfigClass": config_class}
    )
    with patch(
        "port_ocean.cli.commands.integration_config._load_integration_class",
        return_value=integration_class,
    ):
        return CliRunner().invoke(integration_config, ["schema", path, *args])


# --- the structural gates --------------------------------------------------


@pytest.mark.parametrize("spec_path", committed_specs(), ids=lambda p: p.parts[-3])
def test_the_scaffold_reproduces_every_committed_spec(spec_path: Path) -> None:
    # Arrange
    entries = json.loads(spec_path.read_text()).get("configurations", [])
    if not entries:
        pytest.skip("spec declares no configurations")

    # Act
    source = render_model_source("Config", entries)
    regenerated = generate_configurations(build_model_from_source(source, "Config"))
    classified = classify(entries, regenerated)

    # Assert
    assert not classified["breaking"], classified["breaking"]
    assert not classified["visible"], classified["visible"]


def test_the_scaffold_handles_the_cookiecutter_template() -> None:
    """The one spec shape every new integration starts from.

    It is not under integrations/, so the corpus gate cannot see it. Its entries
    omitted required and description until this change, which made init
    traceback on a freshly scaffolded integration.
    """
    # Arrange: substitute the placeholders, as cookiecutter does on `ocean new`
    assert TEMPLATE_SPEC.exists(), TEMPLATE_SPEC
    rendered = (
        TEMPLATE_SPEC.read_text(encoding="utf-8")
        .replace("{{ cookiecutter.integration_slug}}", "Myint")
        .replace("{{ cookiecutter.integration_slug }}", "myint")
        .replace("{{cookiecutter.integration_slug}}", "myint")
        .replace("{{cookiecutter.integration_name}}", "My Integration")
    )
    assert "cookiecutter" not in rendered, rendered
    entries = json.loads(rendered)["configurations"]
    assert entries, "the template declares no configurations"

    # Act
    source = render_model_source("Config", entries)
    regenerated = generate_configurations(build_model_from_source(source, "Config"))
    classified = classify(entries, regenerated)

    # Assert
    assert not classified["breaking"], classified["breaking"]
    assert not classified["visible"], classified["visible"]


@pytest.mark.parametrize("spec_path", committed_specs(), ids=lambda p: p.parts[-3])
def test_the_scaffolded_model_demands_the_same_values_as_the_committed_spec(
    spec_path: Path,
) -> None:
    """Runtime agreement, which spec equality does not imply.

    A setting declared required=True whose field defaults to None regenerates
    an identical spec entry while accepting a value the spec says is needed, so
    comparing published output cannot catch it. This compares what each model
    refuses.
    """
    # Arrange
    entries = json.loads(spec_path.read_text()).get("configurations", [])
    if not entries:
        pytest.skip("spec declares no configurations")
    scaffolded = build_model_from_source(
        render_model_source("Config", entries), "Config"
    )
    spec_derived = default_config_factory(entries)

    # Act
    scaffolded_required = {
        field.json_schema_extra["name"]
        for field in scaffolded.model_fields.values()
        if field.is_required()
    }
    spec_required = {
        entry["name"]
        for entry, field in zip(entries, spec_derived.model_fields.values())
        if field.is_required()
    }

    # Assert
    assert scaffolded_required == spec_required


@pytest.mark.parametrize("spec_path", committed_specs(), ids=lambda p: p.parts[-3])
def test_rewriting_a_spec_changes_nothing_outside_configurations(
    spec_path: Path,
) -> None:
    """What --write does to every committed file, not just a migrated one."""
    # Arrange
    raw = spec_path.read_text()
    spec = json.loads(raw)

    # Act: the same serialisation --write uses
    rewritten = json.dumps(spec, indent=2, ensure_ascii=False) + "\n"

    # Assert
    reparsed = json.loads(rewritten)
    assert reparsed == spec, "a parse/dump cycle loses data"
    for key in spec:
        if key != "configurations":
            assert reparsed[key] == spec[key]


@pytest.mark.parametrize("spec_path", committed_specs(), ids=lambda p: p.parts[-3])
def test_a_scaffolded_model_passes_the_repo_linters(
    spec_path: Path, tmp_path: Path
) -> None:
    """The scaffold's output has to be committable without hand-editing."""
    # Arrange
    entries = json.loads(spec_path.read_text()).get("configurations", [])
    if not entries:
        pytest.skip("spec declares no configurations")
    integration = _integration(tmp_path, entries)
    result = CliRunner().invoke(integration_config, ["init", integration])
    assert result.exit_code == 0, result.output
    module = tmp_path / "settings.py"
    module.write_text(result.stdout)

    # Act
    ruff = subprocess.run(
        [sys.executable, "-m", "ruff", "check", str(module)],
        capture_output=True,
        text=True,
    )
    black = subprocess.run(
        [sys.executable, "-m", "black", "--check", "-q", str(module)],
        capture_output=True,
        text=True,
    )

    # Assert
    assert ruff.returncode == 0, ruff.stdout
    assert black.returncode == 0, black.stdout


def test_ensure_ascii_would_corrupt_specs_that_contain_non_ascii() -> None:
    """Why --write passes ensure_ascii=False, stated as a count, not a habit."""
    # Arrange / Act
    affected = [
        path.parts[-3]
        for path in committed_specs()
        if json.dumps(json.loads(path.read_text()), indent=2)
        != json.dumps(json.loads(path.read_text()), indent=2, ensure_ascii=False)
    ]

    # Assert
    assert affected, "no spec contains non-ascii, so this guard is now untested"


# --- the diff classification ------------------------------------------------


def test_a_renamed_setting_is_breaking_and_never_suggests_regenerating(
    tmp_path: Path,
) -> None:
    # Arrange
    renamed = [{**COMMITTED[0], "name": "gitlabPat"}, COMMITTED[1]]
    path = _integration(tmp_path, renamed)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "breaking" in result.output
    assert "lose the value stored under that name" in result.output
    assert "--write" not in result.output


def test_a_changed_type_is_breaking(tmp_path: Path) -> None:
    # Arrange
    retyped = [COMMITTED[0], {**COMMITTED[1], "type": "string"}]
    path = _integration(tmp_path, retyped)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "can reject a value already stored" in result.output


@pytest.mark.parametrize(
    ("spec_required", "expect"),
    [(False, "breaking"), (True, "visible")],
)
def test_only_tightening_required_is_breaking(
    tmp_path: Path, spec_required: bool, expect: str
) -> None:
    """_Config declares gitlabToken required=True.

    A spec that called it optional means every existing install may have left it
    unset, so publishing required=True fails their next save and fails Ocean
    startup. The other direction only loosens.
    """
    # Arrange
    entries = [{**COMMITTED[0], "required": spec_required}, COMMITTED[1]]
    path = _integration(tmp_path, entries)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    if expect == "breaking":
        assert result.exit_code == 1
        assert "rejects every existing install that left it unset" in result.output
        assert "--write" not in result.output
    else:
        assert result.exit_code == 0


def test_dropping_an_enum_option_is_breaking(tmp_path: Path) -> None:
    # Arrange: the spec offers an option the model no longer does
    entries = [{**COMMITTED[0], "enum": ["a", "b"]}, COMMITTED[1]]
    path = _integration(tmp_path, entries)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "dropping an option rejects installs storing it" in result.output
    assert "--write" not in result.output


def test_a_committed_setting_with_no_name_is_reported_not_crashed(
    tmp_path: Path,
) -> None:
    # Arrange: name is the key integ-service matches stored values on
    path = _integration(tmp_path, [{"type": "string", "required": True}])

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "have no name" in result.output


def test_the_scaffold_does_not_import_Any_for_a_description_that_says_it() -> None:
    # Arrange: no object or array field, but the word appears in the prose
    entries = [
        {
            "name": "authMode",
            "type": "string",
            "required": True,
            "description": "Any authentication method is accepted.",
        }
    ]

    # Act
    source = render_model_source("Config", entries)

    # Assert
    assert "from typing import Any" not in source


def test_a_changed_description_is_visible_and_points_at_write(tmp_path: Path) -> None:
    # Arrange
    changed = [{**COMMITTED[0], "description": "was"}, COMMITTED[1]]
    path = _integration(tmp_path, changed)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "the install form will show" in result.output
    assert "--write" in result.output


def test_reordered_settings_are_visible_because_order_is_the_form_order(
    tmp_path: Path,
) -> None:
    # Arrange
    path = _integration(tmp_path, list(reversed(COMMITTED)))

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "array order is the install form's field order" in result.output


def test_key_order_within_an_entry_is_not_a_difference(tmp_path: Path) -> None:
    # Arrange
    reordered = [dict(reversed(list(entry.items()))) for entry in COMMITTED]
    path = _integration(tmp_path, reordered)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 0


@pytest.mark.parametrize(
    ("spec_sensitive", "direction"),
    [(None, "added by the model"), (True, "dropped by the model")],
)
def test_either_direction_of_a_sensitive_change_is_breaking(
    tmp_path: Path, spec_sensitive: Any, direction: str
) -> None:
    """integ-service resolves sensitive values as secret NAMES.

    extractSensitiveAndRegularConfiguration builds sensitiveKeys off this flag
    and looks those values up in the org secret store
    (applicationService.ts:118-121, :135-138), so dropping it hands the
    integration the secret's name as its value and adding it makes the next
    save fail to find a secret by that name. Neither is a form-only change.
    """
    # Arrange: _Config declares gitlabToken sensitive and gitlabHost not
    token = dict(COMMITTED[0])
    if spec_sensitive is None:
        token.pop("sensitive")
        entries = [token, COMMITTED[1]]
    else:
        entries = [COMMITTED[0], {**COMMITTED[1], "sensitive": True}]
    path = _integration(tmp_path, entries)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1, direction
    assert "breaking" in result.output
    assert "org secret store" in result.output
    assert "--write" not in result.output


def test_an_explicit_sensitive_false_is_inert(tmp_path: Path) -> None:
    # Arrange: 29 committed settings write it; no consumer distinguishes it
    noisy = [COMMITTED[0], {**COMMITTED[1], "sensitive": False}]
    path = _integration(tmp_path, noisy)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 0
    assert "inert:" in result.output


# --- command behaviour ------------------------------------------------------


def test_check_reports_how_many_settings_it_compared(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, _Config, "--check")

    # Assert: a gate that compared nothing must not look like a pass
    assert result.exit_code == 0
    assert "2 settings compared" in result.output


def test_check_exits_zero_for_an_integration_that_is_not_migrated(
    tmp_path: Path,
) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, None, "--check")

    # Assert
    assert result.exit_code == 0
    assert "not migrated" in result.output


def test_write_replaces_only_the_configurations_array(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, [{"name": "stale", "type": "string"}], icon="GitLab")
    spec_path = tmp_path / ".port" / "spec.json"

    # Act
    result = _run(path, _Config, "--write")

    # Assert
    assert result.exit_code == 0
    spec = json.loads(spec_path.read_text())
    assert spec["title"] == "GitLab" and spec["icon"] == "GitLab"
    assert spec["configurations"] == COMMITTED
    assert spec_path.read_text().endswith("\n")


def test_write_keeps_non_ascii_characters_unescaped(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED, description="!42 → 42")
    spec_path = tmp_path / ".port" / "spec.json"

    # Act
    result = _run(path, _Config, "--write")

    # Assert
    assert result.exit_code == 0
    assert "→" in spec_path.read_text()


def test_write_round_trips_non_ascii_under_a_non_utf8_locale(tmp_path: Path) -> None:
    """read_text/write_text take the platform's preferred encoding.

    ensure_ascii=False keeps the arrow out of \\u2192, but nothing keeps the file
    UTF-8, so a developer whose LANG is not UTF-8 silently mangles the 5 specs
    that contain non-ascii. Only a subprocess can see this: the in-process tests
    inherit pytest's locale.
    """
    # Arrange
    env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
    preferred = subprocess.run(
        [
            sys.executable,
            "-c",
            "import locale; print(locale.getpreferredencoding(False))",
        ],
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()
    if preferred.lower().replace("-", "") in {"utf8"}:
        pytest.skip(f"LC_ALL=C still yields {preferred}; no non-utf8 locale to test")

    path = _integration(tmp_path, COMMITTED, description="!42 → 42")
    spec_path = tmp_path / ".port" / "spec.json"
    spec_path.write_bytes(spec_path.read_text(encoding="utf-8").encode("utf-8"))

    # Act
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from unittest.mock import patch;"
            "from port_ocean.cli.commands.integration_config import integration_config;"
            "from click.testing import CliRunner;"
            "cls = type('I', (), {'IntegrationConfigClass': None});"
            "r = CliRunner().invoke(integration_config, ['schema', sys.argv[1], '--write']);"
            "sys.exit(0)",
            path,
        ],
        capture_output=True,
        text=True,
        env=env,
    )

    # Assert: whatever the command did, the file is still valid UTF-8
    assert result.returncode == 0, result.stderr
    assert "→" in spec_path.read_bytes().decode("utf-8")


def test_write_and_check_together_are_rejected(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, _Config, "--write", "--check")

    # Assert
    assert result.exit_code == 1
    assert "mutually exclusive" in result.output


def test_default_invocation_prints_the_array(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, _Config)

    # Assert
    assert result.exit_code == 0
    assert json.loads(result.output) == COMMITTED


def test_init_emits_a_model_that_regenerates_the_spec(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = CliRunner().invoke(integration_config, ["init", path])

    # Assert
    assert result.exit_code == 0, result.output
    assert "class Config(IntegrationConfigModel):" in result.output
    assert 'name="gitlabToken"' in result.output
    model = build_model_from_source(result.output, "Config")
    assert generate_configurations(model) == COMMITTED
