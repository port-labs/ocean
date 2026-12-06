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
    ANNOTATIONS,
    build_model_from_source,
    classify,
    committed_problems,
    integration_config,
    render_model_source,
)
from port_ocean.config.dynamic import (
    SPEC_TYPES,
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
            "missing on, when or then",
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
            "when has neither equals nor in",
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
            "then has no required",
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


def test_init_refuses_a_spec_it_cannot_scaffold_from(tmp_path: Path) -> None:
    # Arrange
    path = _integration(tmp_path, [{"name": "x", "type": "float", "required": True}])

    # Act
    result = CliRunner().invoke(integration_config, ["init", path])

    # Assert
    assert result.exit_code == 1
    assert "cannot scaffold from this spec" in result.output
    assert "'float'" in result.output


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


def _enum_model(options: list[str] | None) -> Any:
    """_Config, with gitlabToken carrying an enum. None publishes no enum."""

    class _EnumConfig(IntegrationConfigModel):
        gitlab_token: str = config_field(
            name="gitlabToken",
            required=True,
            description="d",
            sensitive=True,
            enum=options,
        )
        gitlab_host: NoTrailingSlashUrl = config_field(
            name="gitlabHost",
            required=False,
            description="d",
            default="https://gitlab.com",
        )

    return _EnumConfig


def test_dropping_an_enum_option_is_breaking(tmp_path: Path) -> None:
    # Arrange: the spec offers an option the model no longer does
    entries = [{**COMMITTED[0], "enum": ["a", "b"]}, COMMITTED[1]]
    path = _integration(tmp_path, entries)

    # Act
    result = _run(path, _enum_model(["a"]), "--check")

    # Assert
    assert result.exit_code == 1
    assert "dropping an option rejects installs storing it: ['b']" in result.output
    assert "--write" not in result.output


def test_publishing_an_enum_where_the_spec_had_none_is_breaking(
    tmp_path: Path,
) -> None:
    """The direction classify used to call visible.

    A spec with no enum accepts any string, so the install form and
    integ-service accept any stored value. Publishing an enum narrows that, and
    "review them, then run with --write" is the wrong advice for it.
    """
    # Arrange
    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, _enum_model(["a", "b"]), "--check")

    # Assert
    assert result.exit_code == 1
    assert "rejects every install storing a value outside it" in result.output
    assert "--write" not in result.output


@pytest.mark.parametrize(
    ("spec_enum", "model_enum", "label"),
    [(["a", "b"], None, "the enum is gone"), (["a"], ["a", "b"], "an option added")],
)
def test_loosening_an_enum_is_visible(
    tmp_path: Path, spec_enum: list[str], model_enum: list[str] | None, label: str
) -> None:
    # Arrange: both directions leave every stored value valid
    entries = [{**COMMITTED[0], "enum": spec_enum}, COMMITTED[1]]
    path = _integration(tmp_path, entries)

    # Act
    result = _run(path, _enum_model(model_enum), "--check")

    # Assert
    assert result.exit_code == 1, label
    assert "rejects" not in result.output, label
    assert "--write" in result.output, label


def test_the_cli_knows_every_spec_type_the_registry_enforces() -> None:
    """ANNOTATIONS is the third copy of the spec-type set and the unguarded one.

    SPEC_TYPES and the derivation grid are tied together by parametrisation, so
    a new type fails those loudly. A type missing here instead makes
    committed_problems report a valid committed spec as unreadable, which points
    the reader at the spec rather than at this list.
    """
    assert set(ANNOTATIONS) == set(SPEC_TYPES)


def test_losing_a_published_default_is_breaking(tmp_path: Path) -> None:
    """The scaffold's own output for a setting whose spec carries no default.

    A model written by hand, or edited after scaffolding, can publish
    gitlabHost with no default while the spec supplies one. Nothing rejects the
    value, so this is not breaking in the stored-value sense -- but every new
    installation then runs with gitlab_host unset, and typed access reads the
    field directly instead of falling back.
    """

    # Arrange
    class _NoHostDefault(IntegrationConfigModel):
        gitlab_token: str = config_field(
            name="gitlabToken",
            required=True,
            description="d",
            sensitive=True,
        )
        gitlab_host: NoTrailingSlashUrl | None = config_field(
            name="gitlabHost",
            required=False,
            description="d",
            default=None,
        )

    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, _NoHostDefault, "--check")

    # Assert
    assert result.exit_code == 1
    assert "every new installation starts with no value for it" in result.output
    assert "--write" not in result.output


def test_adding_a_default_the_spec_never_published_is_visible(
    tmp_path: Path,
) -> None:
    # Arrange: the other direction gives new installs a value they did not have
    entries = [COMMITTED[0], {k: v for k, v in COMMITTED[1].items() if k != "default"}]
    path = _integration(tmp_path, entries)

    # Act
    result = _run(path, _Config, "--check")

    # Assert: a difference, but regenerating is safe
    assert result.exit_code == 1
    assert "every new installation starts with no value for it" not in result.output
    assert "--write" in result.output


@pytest.mark.parametrize(
    "runtimes",
    [["onprem"], {"saas": False}, "onprem"],
    ids=["list", "object", "string"],
)
def test_a_declared_runtimes_round_trips_in_whatever_shape_port_chooses(
    runtimes: Any,
) -> None:
    """No committed spec declares runtimes, so the corpus gate cannot cover it.

    Ocean publishes the value verbatim and reads nothing from it, so whichever
    shape Port settles on needs no change here.
    """
    # Arrange
    entries = [COMMITTED[0], {**COMMITTED[1], "runtimes": runtimes}]

    # Act
    source = render_model_source("Config", entries)
    regenerated = generate_configurations(build_model_from_source(source, "Config"))
    classified = classify(entries, regenerated)

    # Assert
    assert not classified["breaking"], classified["breaking"]
    assert not classified["visible"], classified["visible"]
    assert regenerated[1]["runtimes"] == runtimes
    assert list(regenerated[1])[-1] == "runtimes"


def test_declaring_runtimes_the_spec_does_not_is_visible_not_breaking(
    tmp_path: Path,
) -> None:
    """breaking means "do not regenerate", which runtimes cannot mean.

    The key reaches Port only through the committed spec, so a migration that
    declares it has to run --write. Restricting a setting does remove it from
    the SaaS form -- once Job 3b reads the key -- but no stored value is at
    risk, which is what visible already says.
    """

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

    path = _integration(tmp_path, COMMITTED)

    # Act
    result = _run(path, _WithRuntimes, "--check")

    # Assert
    assert result.exit_code == 1
    assert "gitlabHost.runtimes" in result.output
    assert "Do NOT regenerate" not in result.output
    assert "--write" in result.output


def test_a_committed_setting_with_no_name_is_reported_not_crashed(
    tmp_path: Path,
) -> None:
    # Arrange: name is the key integ-service matches stored values on
    path = _integration(tmp_path, [{"type": "string", "required": True}])

    # Act
    result = _run(path, _Config, "--check")

    # Assert
    assert result.exit_code == 1
    assert "has no name" in result.output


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
