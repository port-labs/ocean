"""CLI commands for the versioned integration definitions"""

import json
import sys
from pathlib import Path

import click

from port_ocean.cli.commands.main import cli_start
from port_ocean.cli.commands.port_app_config import _load_integration_class
from port_ocean.core.integration_definitions import (
    DEFINITIONS,
    UnknownDefinitionError,
    build_definition,
    select_definitions,
)


def _parse_only(
    _ctx: click.Context, _param: click.Parameter, value: str | None
) -> list[str] | None:
    if value is None:
        return None
    types = [item.strip() for item in value.split(",") if item.strip()]
    if not types:
        raise click.BadParameter("must contain at least one definition type")
    return types


@cli_start.group("definitions")
def definitions() -> None:
    """Commands related to the integration's versioned definitions"""
    pass


@definitions.command("list")
def definitions_list() -> None:
    """Print the definition types and the file name each one is published as."""
    for definition in DEFINITIONS.values():
        click.echo(f"{definition.type}\t{definition.file_name}")


@definitions.command("export")
@click.argument("path", default=".", type=click.Path(exists=True))
@click.option(
    "-o",
    "--output-dir",
    "output_dir",
    required=True,
    type=click.Path(),
    help="Directory the definition files are written to.",
)
@click.option(
    "--only",
    "only",
    default=None,
    callback=_parse_only,
    help="Comma separated definition types to export. Defaults to all of them.",
)
@click.option(
    "--pretty/--compact",
    "pretty",
    default=True,
    help="Pretty print JSON output (default: pretty).",
)
def definitions_export(
    path: str,
    output_dir: str,
    only: list[str] | None,
    pretty: bool,
) -> None:
    """
    Export the integration's definitions as JSON files.

    PATH: Path to the integration directory (default: current directory).

    A definition the integration does not have is skipped. A definition that
    fails to build is reported and the others are still written; the exit code
    is then non-zero.
    """
    try:
        selected = select_definitions(only)
    except UnknownDefinitionError as error:
        click.echo(str(error), err=True)
        sys.exit(1)

    integration_class = _load_integration_class(path)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    indent = 2 if pretty else None

    failed = False
    for definition in selected:
        try:
            content = build_definition(definition, integration_class, Path(path))
        except Exception as error:
            failed = True
            click.echo(f"Failed to build '{definition.type}': {error}", err=True)
            continue
        if content is None:
            click.echo(f"Skipped '{definition.type}': nothing to publish", err=True)
            continue
        target = output_path / definition.file_name
        target.write_text(json.dumps(content, indent=indent))
        click.echo(
            click.style(f"Wrote {definition.type} to {target}", fg="green"), err=True
        )

    if failed:
        sys.exit(1)
