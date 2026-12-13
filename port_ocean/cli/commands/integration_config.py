"""CLI commands for integration-config"""

import json
import sys
from pathlib import Path
from typing import Any

import click

from port_ocean.cli.commands.main import cli_start
from port_ocean.cli.commands.port_app_config import _load_integration_class
from port_ocean.config.dynamic import generate_configurations
from port_ocean.exceptions.spec import SpecFileError
from port_ocean.integration_settings import (
    build_model_from_source,
    committed_problems,
    differences,
    render_model_source,
)
from port_ocean.utils.misc import get_spec_file


def _spec_path(path: str) -> Path:
    return Path(path) / ".port" / "spec.json"


def _read_spec(path: str) -> dict[str, Any]:
    """Through ``get_spec_file``, so a malformed spec is refused here.

    Reading the file directly would accept a JSON array or a bare string as a
    spec and fail later on ``.get``. Every refusal in this module echoes a line
    and exits one, so the four ways a spec file can be unusable -- absent,
    unreadable, not UTF-8, not a JSON object -- all have to end that way too
    rather than reaching the operator as a traceback.
    """
    try:
        spec = get_spec_file(Path(path))
    except SpecFileError as error:
        click.echo(str(error), err=True)
        sys.exit(1)
    except (OSError, UnicodeDecodeError) as error:
        # get_spec_file reads the file before parsing it, so an unreadable or
        # non-UTF-8 spec raises before SpecFileError can wrap it.
        click.echo(f"Failed to read {_spec_path(path)}: {error}", err=True)
        sys.exit(1)

    if spec is None:
        click.echo(f"No spec file at {_spec_path(path)}", err=True)
        sys.exit(1)
    return spec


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
    declares no IntegrationConfigClass reports that and exits one, because
    nothing was compared.
    """
    if write and check:
        click.echo("--write and --check are mutually exclusive", err=True)
        sys.exit(1)

    config_class = _load_integration_class(path).IntegrationConfigClass
    if config_class is None:
        # Non-zero, because nothing was compared: a zero here reads as a pass
        # to anything that only looks at the exit code.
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
