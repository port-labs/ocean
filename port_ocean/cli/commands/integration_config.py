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

from port_ocean.cli.commands.main import cli_start
from port_ocean.cli.commands.port_app_config import _load_integration_class
from port_ocean.config.dynamic import generate_configurations

ANNOTATIONS = {
    "string": "str",
    "url": "NoTrailingSlashUrl",
    "integer": "int",
    "boolean": "bool",
    "object": "dict[str, Any]",
    "array": "list[Any]",
}

PASS_THROUGH = ("title", "enum", "format", "example", "items", "runtimes")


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
            "Python field name. Rename the field in the model and declare the "
            "published name with config_field(name=...)."
        )
    return name


def render_model_source(class_name: str, entries: list[dict[str, Any]]) -> str:
    """Python source for the model that reproduces *entries* exactly."""
    body = []
    for entry in entries:
        annotation = ANNOTATIONS[entry["type"]]
        has_default = "default" in entry
        # required is optional in the spec schema (Configuration.required defaults
        # to False) and the cookiecutter template omits both it and description.
        required = entry.get("required", False)
        # A required setting with no committed default must stay required in the
        # model too, or production would accept a value the spec says is needed.
        optional = not has_default and not required
        if optional:
            annotation += " | None"

        args = [
            f"name={entry['name']!r}",
            f"required={required!r}",
            f"description={entry.get('description', '')!r}",
        ]
        for key in PASS_THROUGH:
            if key in entry:
                args.append(f"{key}={entry[key]!r}")
        if entry.get("sensitive"):
            args.append("sensitive=True")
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
    try:
        import black
    except ImportError:  # pragma: no cover - black is a dev dependency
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
        if entry.get("type") not in ANNOTATIONS:
            problems.append(
                f"{where} has type {entry.get('type')!r}, which is not one of "
                f"{', '.join(sorted(ANNOTATIONS))}"
            )
        for dependency in entry.get("dependencies") or []:
            if not isinstance(dependency, dict) or not {"on", "when", "then"} <= set(
                dependency
            ):
                problems.append(
                    f"{where} has a dependency missing on, when or then: {dependency!r}"
                )
            elif "required" not in (dependency.get("then") or {}):
                problems.append(
                    f"{where} has a dependency whose then has no required: "
                    f"{dependency['then']!r}"
                )
            elif not {"equals", "in"} & set(dependency.get("when") or {}):
                # _render_dependency reads one or the other directly.
                problems.append(
                    f"{where} has a dependency whose when has neither equals nor in: "
                    f"{dependency['when']!r}"
                )
    return problems


def classify(
    committed: list[dict[str, Any]],
    generated: list[dict[str, Any]],
) -> dict[str, list[str]]:
    """Diffs split by what they do to an installed integration.

    breaking: a published name appears or disappears, so integ-service stops
    matching the customer's stored value for it, a type change means the model
    no longer accepts a value they have stored, or a published default is lost,
    so a new installation runs with nothing where the spec supplied a value.
    visible: the install form renders differently, no data is at risk.
    inert: no consumer can observe it.
    """
    out: dict[str, list[str]] = {"breaking": [], "visible": [], "inert": []}
    out["breaking"].extend(committed_problems(committed))
    by_name = {
        entry["name"]: entry
        for entry in committed
        if isinstance(entry, dict) and entry.get("name")
    }
    generated_by_name = {entry["name"]: entry for entry in generated}

    for name in by_name:
        if name not in generated_by_name:
            out["breaking"].append(
                f"{name}: published by the spec, absent from the model. Declare it "
                f"with config_field(name={name!r}, ...) rather than regenerating, or "
                "customers lose the value stored under that name."
            )
    for name in generated_by_name:
        if name not in by_name:
            out["breaking"].append(
                f"{name}: produced by the model, absent from the spec. If this renames "
                "an existing setting, declare the published name instead."
            )

    for name, generated_entry in generated_by_name.items():
        committed_entry = by_name.get(name)
        if committed_entry is None:
            continue
        for key in sorted(set(committed_entry) | set(generated_entry)):
            was, now = committed_entry.get(key), generated_entry.get(key)
            if was == now:
                continue
            line = f"{name}.{key}: spec={was!r} model={now!r}"
            if key == "type":
                out["breaking"].append(
                    f"{line} — a type change can reject a value already stored."
                )
            elif key == "required" and not was and now:
                # Loosening is safe; demanding a value the spec called optional
                # fails the next save for every install that never set it, and
                # fails Ocean startup for anyone running without it.
                out["breaking"].append(
                    f"{line} — making a setting required rejects every existing "
                    "install that left it unset."
                )
            elif key == "enum":
                if was is None:
                    out["breaking"].append(
                        f"{line} — a spec publishing no enum accepts any value, so "
                        "publishing one rejects every install storing a value "
                        "outside it."
                    )
                elif now is not None and not set(was) <= set(now):
                    out["breaking"].append(
                        f"{line} — dropping an option rejects installs storing it: "
                        f"{sorted(set(was) - set(now))}."
                    )
                else:
                    # The enum is gone, making the field free text again, or it
                    # only gained options. Every stored value still validates.
                    out["visible"].append(line)
            elif key == "sensitive" and bool(was) != bool(now):
                # integ-service builds sensitiveKeys off this flag and resolves
                # those values as secret NAMES against the org secret store
                # (applicationService.ts:118-121, :135-138). Dropping it hands
                # the integration the secret's name as its value; adding it makes
                # the next save fail to find a secret by that name.
                out["breaking"].append(
                    f"{line} — sensitive decides whether the stored value is read "
                    "from the org secret store, so changing it breaks every "
                    "existing install of this integration."
                )
            elif key == "default" and now is None:
                # spec_entry omits default when None, so an absent generated
                # default means the model declares none. The published default
                # is what a new install starts with, and the integration reads
                # the field directly once it is typed.
                out["breaking"].append(
                    f"{line} — the spec publishes a default the model does not, so "
                    "every new installation starts with no value for it."
                )
            elif key == "sensitive":
                out["inert"].append(line)
            else:
                out["visible"].append(line)

    committed_order = [n for n in by_name if n in generated_by_name]
    generated_order = [n for n in generated_by_name if n in by_name]
    if committed_order != generated_order:
        out["visible"].append(
            "setting order differs, and array order is the install form's field order: "
            f"spec={committed_order} model={generated_order}"
        )
    return out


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
def integration_config_init(path: str, class_name: str) -> None:
    """
    Scaffold the settings model from the committed .port/spec.json.

    PATH: Path to the integration directory (default: current directory).

    Prints a model that regenerates the committed configurations array exactly,
    verified before printing. Paste it into integration.py and set it as the
    integration's IntegrationConfigClass.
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

    source = render_model_source(class_name, entries)
    regenerated = generate_configurations(build_model_from_source(source, class_name))
    classified = classify(entries, regenerated)
    unsafe = classified["breaking"] + classified["visible"]
    if unsafe:
        click.echo(f"{path}: the scaffold does not reproduce the spec:", err=True)
        for line in unsafe:
            click.echo(f"  {line}", err=True)
        sys.exit(1)

    # nl=False: the formatter already terminates the source, and an extra
    # newline makes the redirected file fail black.
    click.echo(source, nl=False)
    for line in classified["inert"]:
        click.echo(f"note: {line}", err=True)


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
    help="Classify the difference against .port/spec.json and exit non-zero "
    "unless every difference is inert.",
)
def integration_config_schema(path: str, write: bool, check: bool) -> None:
    """
    Generate the spec.json configurations array from the integration's model.

    PATH: Path to the integration directory (default: current directory).

    Prints the array by default. --write rewrites the whole spec file with the
    generated array in place, so a spec with hand-compacted JSON elsewhere is
    reflowed once. Integrations that declare no IntegrationConfigClass report
    that and exit zero, so --check is safe to run across the repository.
    """
    if write and check:
        click.echo("--write and --check are mutually exclusive", err=True)
        sys.exit(1)

    config_class = _load_integration_class(path).IntegrationConfigClass
    if config_class is None:
        click.echo(f"{path}: no IntegrationConfigClass, not migrated", err=True)
        return

    generated = generate_configurations(config_class)

    if not write and not check:
        click.echo(json.dumps(generated, indent=2, ensure_ascii=False))
        return

    spec = _read_spec(path)
    spec_path = _spec_path(path)

    if write:
        spec["configurations"] = generated
        spec_path.write_text(
            json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        click.echo(click.style(f"Updated {spec_path}", fg="green"), err=True)
        return

    classified = classify(spec.get("configurations", []), generated)
    for line in classified["inert"]:
        click.echo(f"inert: {line}", err=True)

    if classified["breaking"]:
        click.echo(
            f"\n{spec_path}: {len(classified['breaking'])} breaking difference(s) "
            "against the committed spec. Do NOT regenerate; fix the model so the "
            "published names and types stay as committed.",
            err=True,
        )
        for line in classified["breaking"]:
            click.echo(f"  {line}", err=True)
    if classified["visible"]:
        click.echo(
            f"\n{spec_path}: {len(classified['visible'])} difference(s) the install "
            "form will show. Review them, then run with --write.",
            err=True,
        )
        for line in classified["visible"]:
            click.echo(f"  {line}", err=True)

    if classified["breaking"] or classified["visible"]:
        sys.exit(1)

    compared = len(generated)
    click.echo(
        click.style(
            f"{spec_path} matches {config_class.__name__}: {compared} settings compared",
            fg="green",
        )
    )
