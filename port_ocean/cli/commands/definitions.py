"""CLI commands for the versioned integration definitions"""

import json
import sys
from pathlib import Path
from typing import Any

import click

from port_ocean.cli.commands.main import cli_start
from port_ocean.cli.commands.port_app_config import _load_integration_class
from port_ocean.core.integration_definitions.base import DefinitionModel
from port_ocean.core.integration_definitions.manifest import (
    MANIFEST_FILE_NAME,
    build_manifest,
)
from port_ocean.core.integration_definitions.registry import (
    DEFINITIONS,
    DefinitionClass,
    select_definitions,
)


def _parse_only(
    _ctx: click.Context, _param: click.Parameter, value: str | None
) -> list[DefinitionClass]:
    types = [item.strip() for item in (value or "").split(",") if item.strip()]
    if value is not None and not types:
        raise click.BadParameter("must contain at least one definition type")
    try:
        return select_definitions(types)
    except ValueError as error:
        raise click.BadParameter(str(error)) from error


@cli_start.group("definitions")
def definitions() -> None:
    """Commands related to the integration's versioned definitions"""
    pass


def _write_json(target: Path, content: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(content, indent=2))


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
    "selected",
    default=None,
    callback=_parse_only,
    help="Comma separated definition types to export. Defaults to all of them.",
)
def definitions_export(
    path: str, output_dir: str, selected: list[DefinitionClass]
) -> None:
    """
    Export the integration's definitions as JSON files.

    PATH: Path to the integration directory (default: current directory).

    Each definition is written to its own file. A definition the integration does
    not have is skipped. A definition that fails to build is reported and the
    others are still written; the exit code is then non-zero.

    manifest.json lists the sha of every definition. It is written last, and only
    when all definitions were exported, so its presence means the export is complete.
    """
    integration_class = _load_integration_class(path)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    manifest_path = output_path / MANIFEST_FILE_NAME
    # A manifest left by an earlier export no longer describes this directory.
    manifest_path.unlink(missing_ok=True)

    exported: dict[str, DefinitionModel] = {}
    failed = False
    for definition in selected:
        try:
            content = definition.build(integration_class, Path(path))
        except Exception as error:
            failed = True
            click.echo(f"Failed to build '{definition.TYPE}': {error}", err=True)
            continue
        if content is None:
            click.echo(f"Skipped '{definition.TYPE}': nothing to publish", err=True)
            continue
        target = output_path / definition.FILE_NAME
        _write_json(target, content.to_json_dict())
        exported[definition.TYPE] = content
        click.echo(f"Wrote {definition.TYPE} to {target}", err=True)

    if failed:
        sys.exit(1)
    if len(selected) == len(DEFINITIONS):
        _write_json(manifest_path, build_manifest(exported).model_dump(by_alias=True))
        click.echo(f"Wrote manifest to {manifest_path}", err=True)
