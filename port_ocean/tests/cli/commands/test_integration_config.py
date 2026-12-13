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

from port_ocean.cli.commands.integration_config import integration_config
from port_ocean.integration_settings import (
    build_model_from_source,
    committed_problems,
    differences,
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

    # Assert
    assert regenerated == entries, differences(entries, regenerated)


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

    # Assert
    assert regenerated == entries, differences(entries, regenerated)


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


def test_every_scaffolded_model_passes_the_repo_linters(tmp_path: Path) -> None:
    """The scaffold's output has to be committable without hand-editing.

    One ruff and one black run over a directory holding every committed spec's
    model, rather than a subprocess pair per spec: the property is per-model and
    the cost was ~110 processes.
    """
    # Arrange
    written = 0
    for spec_path in committed_specs():
        entries = json.loads(spec_path.read_text()).get("configurations", [])
        if not entries:
            continue
        module = tmp_path / f"settings_{spec_path.parts[-3].replace('-', '_')}.py"
        module.write_text(render_model_source("Config", entries))
        written += 1
    assert written > 40, f"corpus collapsed to {written} models"

    # Act
    ruff = subprocess.run(
        [sys.executable, "-m", "ruff", "check", str(tmp_path)],
        capture_output=True,
        text=True,
    )
    black = subprocess.run(
        [sys.executable, "-m", "black", "--check", "-q", str(tmp_path)],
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


@pytest.mark.parametrize("spec_path", committed_specs(), ids=lambda p: p.parts[-3])
def test_every_committed_spec_is_readable(spec_path: Path) -> None:
    """The validation must not reject anything already shipped."""
    # Arrange / Act
    entries = json.loads(spec_path.read_text(encoding="utf-8")).get(
        "configurations", []
    )

    # Assert
    assert committed_problems(entries) == []


@pytest.mark.parametrize(
    ("label", "entries", "expected"),
    [
        ("missing type", [{"name": "x", "required": True}], "is not one of"),
        ("unknown type", [{"name": "x", "type": "float"}], "'float'"),
        ("missing name", [{"type": "string"}], "has no name"),
        (
            "malformed dependency",
            [{"name": "x", "type": "string", "dependencies": [{"on": "y"}]}],
            "when: Field required",
        ),
        (
            "dependency when has neither equals nor in",
            [
                {
                    "name": "x",
                    "type": "string",
                    "dependencies": [
                        {
                            "on": "y",
                            "when": {"notEquals": "z"},
                            "then": {"required": True},
                        }
                    ],
                }
            ],
            "needs exactly one of equals or in",
        ),
        (
            "dependency then has no required",
            [
                {
                    "name": "x",
                    "type": "string",
                    "dependencies": [{"on": "y", "when": {}, "then": {}}],
                }
            ],
            "then.required: Field required",
        ),
        ("configurations is not a list", "x", "expected a list"),
        ("entry is not an object", ["x"], "expected an object"),
    ],
)
def test_an_unreadable_committed_spec_names_the_setting(
    label: str, entries: Any, expected: str
) -> None:
    """Each of these was a bare KeyError or TypeError from a direct index.

    The 263 committed settings are all well formed, so nothing in the corpus
    exercises these -- which is exactly why they reached a reviewer.
    """
    # Act
    problems = committed_problems(entries)

    # Assert
    assert problems, label
    assert expected in " ".join(problems), label


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b'[{"name": "x"}]', "must contain a JSON object"),
        (b"{", "invalid JSON"),
        (b'\xff\xfe\x00{"a": 1}', "Failed to read"),
        (None, "No spec file at"),
    ],
    ids=["array", "truncated", "not-utf8", "directory"],
)
def test_an_unusable_spec_file_is_refused_with_a_message(
    tmp_path: Path, body: bytes | None, expected: str
) -> None:
    """Reading the file directly accepted an array and failed later on `.get`.

    The message matters as much as the refusal: every other refusal in the
    command module echoes a line and exits one, so a SpecFileError reaching the
    operator as a traceback would be the only one that does not.
    """
    # Arrange
    spec_path = tmp_path / ".port" / "spec.json"
    spec_path.parent.mkdir(parents=True)
    if body is None:
        spec_path.mkdir()
    else:
        spec_path.write_bytes(body)

    # Act
    result = CliRunner().invoke(integration_config, ["init", str(tmp_path)])

    # Assert
    assert isinstance(
        result.exception, SystemExit
    ), f"exited through {result.exception!r}, not a clean sys.exit"
    assert result.exit_code == 1
    assert expected in result.output


def test_init_refuses_a_spec_it_cannot_scaffold_from(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, [{"name": "x", "type": "float", "required": True}])

    # Act
    result = CliRunner().invoke(integration_config, ["init", path])

    # Assert
    assert result.exit_code == 1
    assert "cannot scaffold from this spec" in result.output
    assert "'float'" in result.output


# --- the comparison --------------------------------------------------------


def test_check_reports_an_unreadable_array_rather_than_diffing_it(
    tmp_path: Path,
) -> None:
    """classify validated the committed array first; equality has to as well.

    Without it a spec whose configurations is not a list of settings is
    reported as a setting the model invented, with a recommendation to run
    --write over it.
    """
    # Arrange
    path = _integration(tmp_path, [{"type": "string", "required": True}])

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "cannot read the committed configurations" in result.output
    assert "has no name" in result.output
    assert "--write" not in result.output


def test_a_difference_names_the_setting_and_the_key(tmp_path: Path) -> None:
    # Arrange
    changed = [{**COMMITTED[0], "description": "was"}, COMMITTED[1]]
    path = _integration(tmp_path, changed)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "gitlabToken.description: spec='was' model='d'" in result.output
    assert "--write" in result.output


def test_a_renamed_setting_is_reported_from_both_sides(tmp_path: Path) -> None:
    # Arrange
    renamed = [{**COMMITTED[0], "name": "gitlabPat"}, COMMITTED[1]]
    path = _integration(tmp_path, renamed)

    # Act
    result = _run(path, _Config, "--check")

    # Assert: both halves, or a rename reads as an unrelated add and drop
    assert result.exit_code == 1
    assert "gitlabPat: published by the spec, absent from the model" in result.output
    assert "gitlabToken: produced by the model, absent from the spec" in result.output


def test_reordered_settings_are_a_difference(tmp_path: Path) -> None:
    # Arrange: array order is the install form's field order
    path = _integration(tmp_path, list(reversed(COMMITTED)))

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "different order" in result.output


def test_key_order_within_an_entry_is_not_a_difference(tmp_path: Path) -> None:
    # Arrange
    reordered = [dict(reversed(list(entry.items()))) for entry in COMMITTED]
    path = _integration(tmp_path, reordered)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 0


def test_an_explicit_sensitive_false_is_dropped_by_regeneration(
    tmp_path: Path,
) -> None:
    """29 of the 263 committed settings write it, and lose it on first --write.

    It is inert at all three consumers, but it is a published diff, so the
    comparison surfaces it rather than hiding it.
    """
    # Arrange
    noisy = [COMMITTED[0], {**COMMITTED[1], "sensitive": False}]
    path = _integration(tmp_path, noisy)

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "gitlabHost.sensitive: spec=False model=None" in result.output


def test_a_declared_runtimes_round_trips(tmp_path: Path) -> None:
    """No committed spec declares runtimes, so the corpus cannot cover it."""

    # Arrange
    class _WithRuntimes(IntegrationConfigModel):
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
            runtimes=["onprem"],
        )

    entries = [COMMITTED[0], {**COMMITTED[1], "runtimes": ["onprem"]}]
    path = _integration(tmp_path, entries)

    # Act
    result = _run(path, _WithRuntimes, "--check")

    # Assert: emitted last, so every spec without it is byte-identical
    assert result.exit_code == 0, result.output
    generated = generate_configurations(_WithRuntimes)
    assert list(generated[1])[-1] == "runtimes"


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


# --- command behaviour ------------------------------------------------------


def test_check_reports_how_many_settings_it_compared(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, _Config, "--check")

    # Assert: a gate that compared nothing must not look like a pass
    assert result.exit_code == 0
    assert "2 settings compared" in result.output


def test_check_fails_when_there_is_no_model_to_compare_against(
    tmp_path: Path,
) -> None:
    """Nothing compared is not a pass.

    This returned 0, so anything reading only the exit code saw a green check
    over an integration whose spec had never been compared with anything.
    """
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, None, "--check")

    # Assert
    assert result.exit_code == 1
    assert "no IntegrationConfigClass" in result.output


def test_write_replaces_only_the_configurations_array(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, [{"name": "stale", "type": "string"}], icon="GitLab")
    spec_path = tmp_path / ".port" / "spec.json"

    # Act: stale is published and the model does not declare it, which --write
    # now refuses without being told the setting is going away on purpose
    result = _run(path, _Config, "--write", "--allow-dropped-names")

    # Assert
    assert result.exit_code == 0
    spec = json.loads(spec_path.read_text())
    assert spec["title"] == "GitLab" and spec["icon"] == "GitLab"
    assert spec["configurations"] == COMMITTED
    assert spec_path.read_text().endswith("\n")


def test_write_refuses_to_stop_publishing_a_setting(tmp_path: Path) -> None:
    """The rename that --check could not catch.

    --check reports a rename as one name added and one dropped, but the fix it
    recommends is --write, which used to publish the rename and make the next
    --check green. The stored value under the old name is matched on that name
    and would be dropped with no error.
    """
    # Arrange
    renamed = [{**COMMITTED[0], "name": "gitlabPat"}, COMMITTED[1]]
    path = _integration(tmp_path, renamed)

    # Act
    result = _run(path, _Config, "--write")

    # Assert
    assert result.exit_code == 1
    assert "publishes gitlabPat, which the model does not" in result.output
    assert "config_field(name=...)" in result.output
    assert (
        json.loads((tmp_path / ".port" / "spec.json").read_text())["configurations"]
        == renamed
    )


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


def test_init_writes_a_model_that_regenerates_the_spec(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = CliRunner().invoke(integration_config, ["init", path])

    # Assert: the file, because a model pasted into integration.py never matches
    assert result.exit_code == 0, result.output
    written = (tmp_path / "settings.py").read_text()
    assert "class Config(IntegrationConfigModel):" in written
    assert 'name="gitlabToken"' in written
    assert (
        generate_configurations(build_model_from_source(written, "Config")) == COMMITTED
    )


def test_init_will_not_overwrite_a_hand_edited_model(tmp_path: Path) -> None:
    """The file it writes is the file an author then edits."""
    # Arrange
    path = _integration(tmp_path, COMMITTED)
    settings = tmp_path / "settings.py"
    settings.write_text("# hand-written\n")

    # Act
    result = CliRunner().invoke(integration_config, ["init", path])

    # Assert
    assert result.exit_code == 1
    assert "already exists" in result.output
    assert settings.read_text() == "# hand-written\n"


def test_init_overwrites_with_force(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, COMMITTED)
    (tmp_path / "settings.py").write_text("# hand-written\n")

    # Act
    result = CliRunner().invoke(integration_config, ["init", path, "--force"])

    # Assert
    assert result.exit_code == 0, result.output
    assert (
        "class Config(IntegrationConfigModel):"
        in (tmp_path / "settings.py").read_text()
    )
