# -*- coding: utf-8 -*-
"""CLI commands for integration-config"""

import json
import keyword
import re
import sys
from pathlib import Path
from typing import Any

import click
from humps import decamelize

try:
    import black
except ImportError:  # pragma: no cover - black is a dev dependency
    black = None  # type: ignore[assignment]

from port_ocean.cli.commands.main import cli_start
from port_ocean.cli.commands.port_app_config import _load_integration_class
from pydantic import TypeAdapter, ValidationError

from port_ocean.config.dynamic import (
    SPEC_KEYS,
    SPEC_TYPES,
    SettingDependency,
    generate_configurations,
)

# Derived from the one key table, so a published key added on the model side
# cannot be missed here: name, required and description are passed positionally
# and sensitive and dependencies are rendered by their own rules below.
PASS_THROUGH = tuple(key.name for key in SPEC_KEYS if key.kwarg)


def _render_header(class_name: str, body: str) -> str:
    """Only the imports the rendered body actually uses, so it is lint-clean."""
    names = ["IntegrationConfigModel", "config_field"]
    for name in (
        "NoTrailingSlashUrl",
        "SettingDependency",
        "DependencyWhen",
        "DependencyThen",
    ):
        if name in body:
            names.append(name)
    imports = ",\n".join(f"    {name}" for name in sorted(names))
    # Decided by the annotations rendered, not the body text: a description or
    # enum value containing the word "Any" would emit an unused import.
    needs_any = any(
        f": {annotation}" in body for annotation in ("dict[str, Any]", "list[Any]")
    )
    typing_import = "from typing import Any\n\n" if needs_any else ""
    return (
        f"{typing_import}from port_ocean.config.dynamic import (\n{imports},\n)\n"
        f"\n\nclass {class_name}(IntegrationConfigModel):\n"
    )


def _render_dependency(dependency: dict[str, Any]) -> str:
    when = dependency["when"]
    if "equals" in when:
        condition = f"equals={when['equals']!r}"
    else:
        condition = f"in_={when['in']!r}"
    return (
        "SettingDependency("
        f"on={dependency['on']!r}, "
        f"when=DependencyWhen({condition}), "
        f"then=DependencyThen(required={dependency['then']['required']!r})"
        ")"
    )


IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")


def _field_name(published_name: str) -> str:
    """The Python field name for a published setting name."""
    name = decamelize(published_name)
    if not IDENTIFIER.fullmatch(name) or keyword.iskeyword(name):
        raise ValueError(
            f"setting {published_name!r} becomes {name!r}, which is not a usable "
            "Python field name. A field must be named for its published setting, so "
            "the setting has to be renamed in the spec."
        )
    return name


def render_model_source(class_name: str, entries: list[dict[str, Any]]) -> str:
    """Python source for the model that reproduces *entries* exactly."""
    body = []
    for entry in entries:
        annotation = SPEC_TYPES[entry["type"]].source
        has_default = "default" in entry
        required = entry["required"]
        # A required setting with no committed default must stay required in the
        # model too, or production would accept a value the spec says is needed.
        optional = not has_default and not required
        if optional:
            annotation += " | None"

        args = [
            f"name={entry['name']!r}",
            f"required={required!r}",
            f"description={entry['description']!r}",
        ]
        for key in PASS_THROUGH:
            if key in entry:
                args.append(f"{key}={entry[key]!r}")
        if "sensitive" in entry:
            args.append(f"sensitive={entry['sensitive']!r}")
        if "dependencies" in entry:
            rendered = ", ".join(_render_dependency(d) for d in entry["dependencies"])
            args.append(f"dependencies=[{rendered}]")
        if has_default:
            args.append(f"default={entry['default']!r}")
        elif optional:
            args.append("default=None")

        joined = ",\n        ".join(args)
        body.append(
            f"    {_field_name(entry['name'])}: {annotation} = config_field(\n"
            f"        {joined},\n"
            f"    )\n"
        )

    rendered = "\n".join(body)
    source = _render_header(class_name, rendered) + rendered
    return _format(source)


def _format(source: str) -> str:
    """Hand the output to the repo's formatter rather than matching it by hand.

    black is a dev dependency and `init` is a dev-time command, but an
    unformatted model is still correct, so a missing formatter is not fatal.
    """
    if black is None:  # pragma: no cover - black is a dev dependency
        return source
    return black.format_str(source, mode=black.Mode())


def build_model_from_source(source: str, class_name: str) -> Any:
    """Execute rendered source and return the model class, so it can be checked."""
    namespace: dict[str, Any] = {}
    exec(compile(source, "<scaffold>", "exec"), namespace)
    return namespace[class_name]


def committed_problems(entries: Any) -> list[str]:
    """Why a committed configurations array cannot be read, per setting.

    The 263 committed settings are all well formed, so every direct index below
    is safe against the corpus and unsafe against anything hand-edited or newly
    scaffolded. Checked here once rather than crashing with a bare KeyError
    somewhere downstream.
    """
    if not isinstance(entries, list):
        return [f"configurations is {type(entries).__name__}, expected a list"]

    problems = []
    for position, entry in enumerate(entries):
        where = f"configurations[{position}]"
        if not isinstance(entry, dict):
            problems.append(f"{where} is {type(entry).__name__}, expected an object")
            continue
        name = entry.get("name")
        where = f"{name!r}" if name else where
        if not name:
            problems.append(
                f"{where} has no name, and the name is the key integ-service "
                "matches a customer's stored value on"
            )
        if entry.get("type") not in SPEC_TYPES:
            problems.append(
                f"{where} has type {entry.get('type')!r}, which is not one of "
                f"{', '.join(sorted(SPEC_TYPES))}"
            )
        for key in ("required", "description"):
            if key not in entry:
                problems.append(
                    f"{where} has no {key}; the scaffold reads it directly because "
                    "every committed setting carries one"
                )
        for dependency in entry.get("dependencies") or []:
            # Parsed rather than hand-checked, so the shape SettingDependency
            # enforces for an author is the shape a committed spec must have.
            try:
                TypeAdapter(SettingDependency).validate_python(dependency)
            except ValidationError as error:
                reasons = "; ".join(
                    f"{'.'.join(str(part) for part in e['loc']) or 'when'}: {e['msg']}"
                    for e in error.errors()
                )
                problems.append(
                    f"{where} has an unusable dependency {dependency!r}: {reasons}"
                )
    return problems


def differences(
    committed: list[dict[str, Any]],
    generated: list[dict[str, Any]],
) -> list[str]:
    """Per-setting differences, so a failed comparison is actionable.

    Equality is the check; this only explains it. Nothing here decides whether a
    difference is safe -- that question is about the previous published version,
    not about the model, and is not asked here.
    """
    by_name = {
        entry["name"]: entry
        for entry in committed
        if isinstance(entry, dict) and entry.get("name")
    }
    generated_by_name = {entry["name"]: entry for entry in generated}

    lines: list[str] = []
    for name in dict.fromkeys([*by_name, *generated_by_name]):
        was, now = by_name.get(name), generated_by_name.get(name)
        if was == now:
            continue
        if was is None:
            lines.append(f"{name}: produced by the model, absent from the spec")
        elif now is None:
            lines.append(f"{name}: published by the spec, absent from the model")
        else:
            for key in sorted(set(was) | set(now)):
                if was.get(key) != now.get(key):
                    lines.append(
                        f"{name}.{key}: spec={was.get(key)!r} model={now.get(key)!r}"
                    )

    if not lines and committed != generated:
        lines.append(
            f"the settings are in a different order: spec={list(by_name)} "
            f"model={list(generated_by_name)}"
        )
    return lines


def _spec_path(path: str) -> Path:
    return Path(path) / ".port" / "spec.json"


def _read_spec(path: str) -> dict[str, Any]:
    spec_path = _spec_path(path)
    if not spec_path.exists():
        click.echo(f"No spec file at {spec_path}", err=True)
        sys.exit(1)
    return json.loads(spec_path.read_text(encoding="utf-8"))


@cli_start.group("integration-config")
def integration_config() -> None:
    """Commands related to integration-config"""
    pass


@integration_config.command("init")
@click.argument("path", default=".", type=click.Path(exists=True))
@click.option(
    "--class-name",
    "class_name",
    default="Config",
    help="Name for the generated model class.",
)
@click.option(
    "--force",
    "force",
    is_flag=True,
    help="Overwrite an existing settings.py.",
)
def integration_config_init(path: str, class_name: str, force: bool) -> None:
    """
    Scaffold the settings model from the committed .port/spec.json.

    PATH: Path to the integration directory (default: current directory).

    Writes settings.py, holding a model that regenerates the committed
    configurations array exactly, verified before it is written. Import it in
    integration.py and set it as the integration's IntegrationConfigClass. The
    model has to live in its own module: one defined in integration.py is
    reloaded as a different class and never matches at runtime.
    """
    entries = _read_spec(path).get("configurations", [])
    if not entries:
        click.echo(f"{path}: spec declares no configurations", err=True)
        return

    problems = committed_problems(entries)
    if problems:
        click.echo(f"{path}: cannot scaffold from this spec:", err=True)
        for problem in problems:
            click.echo(f"  {problem}", err=True)
        sys.exit(1)

    destination = Path(path) / "settings.py"
    if destination.exists() and not force:
        click.echo(
            f"{destination} already exists. It is hand-edited after scaffolding, so "
            "init will not replace it; pass --force to overwrite.",
            err=True,
        )
        sys.exit(1)

    source = render_model_source(class_name, entries)
    regenerated = generate_configurations(build_model_from_source(source, class_name))
    if regenerated != entries:
        click.echo(f"{path}: the scaffold does not reproduce the spec:", err=True)
        for line in differences(entries, regenerated):
            click.echo(f"  {line}", err=True)
        sys.exit(1)

    destination.write_text(source, encoding="utf-8")
    click.echo(click.style(f"Wrote {destination}", fg="green"), err=True)


@integration_config.command("schema")
@click.argument("path", default=".", type=click.Path(exists=True))
@click.option(
    "--write",
    "write",
    is_flag=True,
    help="Rewrite the integration's .port/spec.json with the generated array.",
)
@click.option(
    "--check",
    "check",
    is_flag=True,
    help="Compare the generated array with the committed one and exit non-zero "
    "if they differ.",
)
@click.option(
    "--allow-dropped-names",
    "allow_dropped_names",
    is_flag=True,
    help="Permit --write to stop publishing a setting name that the committed "
    "spec publishes today.",
)
def integration_config_schema(
    path: str, write: bool, check: bool, allow_dropped_names: bool
) -> None:
    """
    Generate the spec.json configurations array from the integration's model.

    PATH: Path to the integration directory (default: current directory).

    Prints the array by default. --write rewrites the whole spec file with the
    generated array in place, so a spec with hand-compacted JSON elsewhere is
    reflowed once, and a setting whose `sensitive` was written as false loses
    the key. --check compares the two and exits non-zero if they differ;
    whether a difference is safe for an existing installation is a question
    about the previously published spec, and nothing here answers it.

    Resolving the model goes through the integration's own integration.py, so
    run this from inside that integration's environment; from core's it fails
    on the integration's imports. The repository-wide check is the settings
    model test in core, which reads settings.py directly. An integration that
    declares no IntegrationConfigClass reports that and exits zero.
    """
    if write and check:
        click.echo("--write and --check are mutually exclusive", err=True)
        sys.exit(1)

    config_class = _load_integration_class(path).IntegrationConfigClass
    if config_class is None:
        # Exit non-zero: this used to report and return 0, which reads as a pass
        # to anything that only looks at the exit code, having compared nothing.
        click.echo(
            f"{path}/integration.py declares no IntegrationConfigClass, so there is "
            "no model to compare the committed spec against. Run "
            "`ocean integration-config init` to scaffold one.",
            err=True,
        )
        sys.exit(1)

    generated = generate_configurations(config_class)

    if not write and not check:
        click.echo(json.dumps(generated, indent=2, ensure_ascii=False))
        return

    spec = _read_spec(path)
    spec_path = _spec_path(path)

    if write:
        dropped = [
            name
            for name in (
                entry.get("name")
                for entry in spec.get("configurations", [])
                if isinstance(entry, dict)
            )
            if name and name not in {entry["name"] for entry in generated}
        ]
        if dropped and not allow_dropped_names:
            # The one thing --write cannot work out from the model alone: the
            # spec it is about to overwrite is the only record of what is
            # published, and a stored value is matched on that name.
            click.echo(
                f"{spec_path} publishes {', '.join(dropped)}, which the model does "
                "not. Regenerating stops publishing them, and a customer's stored "
                "value is matched on the published name, so it would be dropped "
                "with no error. Declare the published name with "
                "config_field(name=...) to keep it, or pass --allow-dropped-names "
                "if the setting is going away on purpose.",
                err=True,
            )
            sys.exit(1)

        spec["configurations"] = generated
        spec_path.write_text(
            json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        click.echo(click.style(f"Updated {spec_path}", fg="green"), err=True)
        return

    committed = spec.get("configurations", [])

    # classify ran this before diffing; equality has to as well, or an
    # unreadable array is reported as a setting the model invented.
    problems = committed_problems(committed)
    if problems:
        click.echo(f"{spec_path}: cannot read the committed configurations:", err=True)
        for problem in problems:
            click.echo(f"  {problem}", err=True)
        sys.exit(1)

    if committed == generated:
        click.echo(
            click.style(
                f"{spec_path} matches {config_class.__name__}: "
                f"{len(generated)} settings compared",
                fg="green",
            )
        )
        return

    click.echo(
        f"\n{spec_path} does not match {config_class.__name__}. Review these, then "
        "run with --write:",
        err=True,
    )
    for line in differences(committed, generated):
        click.echo(f"  {line}", err=True)
    sys.exit(1)
