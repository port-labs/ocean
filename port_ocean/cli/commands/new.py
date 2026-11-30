# -*- coding: utf-8 -*-

import json
import os
import sys
import tempfile
from typing import Any

import click
from cookiecutter.main import cookiecutter  # type: ignore
from pydantic import BaseModel

from port_ocean.cli.commands.main import cli_start, console, print_logo
from port_ocean.cli.utils import cli_root_path


def add_vscode_configuration(result: str, name: str) -> None:
    vscode_entry_root_path = "${workspaceFolder}/integrations/" + name
    new_vscode_entry = {
        "console": "integratedTerminal",
        "cwd": vscode_entry_root_path,
        "envFile": f"{vscode_entry_root_path}/.env",
        "justMyCode": True,
        "name": f"Run {name} integration",
        "program": f"{vscode_entry_root_path}/debug.py",
        "python": f"{vscode_entry_root_path}/.venv/bin/python",
        "request": "launch",
        "type": "debugpy",
    }

    vs_code_json_path = os.path.join(os.path.dirname(result), "../.vscode/launch.json")
    if not os.path.exists(vs_code_json_path):
        return
    vs_code_json = json.load(open(vs_code_json_path, "r"))
    vs_code_json["configurations"].append(new_vscode_entry)

    with open(vs_code_json_path, "w") as vs_code_json_file:
        json.dump(vs_code_json, vs_code_json_file, indent=2)
        vs_code_json_file.write("\n")


def stdin_is_tty() -> bool:
    return sys.stdin.isatty()


class CookiecutterContext(BaseModel):
    """Values passed to the template; keys match cookiecutter.json. Unset values use the template defaults."""

    is_private_integration: bool
    integration_name: str | None = None
    integration_slug: str | None = None
    integration_short_description: str | None = None
    full_name: str | None = None
    email: str | None = None
    is_us_region: bool | None = None
    port_client_id: str | None = None
    port_client_secret: str | None = None


def build_extra_context(
    is_private_integration: bool,
    name: str | None,
    slug: str | None,
    description: str | None,
    full_name: str | None,
    email: str | None,
    is_us_region: bool | None,
    port_client_id: str | None,
    port_client_secret: str | None,
) -> dict[str, Any]:
    if name is not None:
        # Without prompts, the template defaults would write help text as credentials.
        port_client_id = port_client_id or ""
        port_client_secret = port_client_secret or ""

    context = CookiecutterContext(
        is_private_integration=is_private_integration,
        integration_name=name,
        integration_slug=slug,
        integration_short_description=description,
        full_name=full_name,
        email=email,
        is_us_region=is_us_region,
        port_client_id=port_client_id,
        port_client_secret=port_client_secret,
    )
    return context.model_dump(exclude_none=True)


@cli_start.command()
@click.argument("path", default=".", type=click.Path(exists=True))
@click.option(
    "--private/--public",
    "is_private_integration",
    is_flag=True,
    default=True,
    help="Handle private integrations scaffolding. (Used for contributing to Ocean when set to public)",
)
@click.option(
    "-n",
    "--name",
    default=None,
    help="Integration name. When set, the integration is generated without prompts.",
)
@click.option(
    "-s",
    "--slug",
    default=None,
    help="Integration directory name. Defaults to the name, lowercased, with spaces as underscores.",
)
@click.option(
    "-d", "--description", default=None, help="Short description of the integration."
)
@click.option("-f", "--full-name", default=None, help="Author's full name.")
@click.option("-e", "--email", default=None, help="Author's email address.")
@click.option(
    "--us-region/--eu-region",
    "is_us_region",
    default=None,
    help="Port region used in the generated .env file.",
)
@click.option(
    "--port-client-id",
    default=None,
    envvar="PORT_CLIENT_ID",
    show_envvar=True,
    help="Port client ID written to the generated .env file.",
)
@click.option(
    "--port-client-secret",
    default=None,
    envvar="PORT_CLIENT_SECRET",
    show_envvar=True,
    help="Port client secret written to the generated .env file. Prefer the environment variable.",
)
@click.option(
    "--vscode",
    "add_vscode_entry",
    is_flag=True,
    default=False,
    help="Add a launch entry to .vscode/launch.json when running without prompts.",
)
def new(
    path: str,
    is_private_integration: bool,
    name: str | None,
    slug: str | None,
    description: str | None,
    full_name: str | None,
    email: str | None,
    is_us_region: bool | None,
    port_client_id: str | None,
    port_client_secret: str | None,
    add_vscode_entry: bool,
) -> None:
    """
    Scaffold a new integration in the given PATH.

    PATH: Path to the integration. If not provided, the current directory will be used.

    Pass -n/--name to generate the integration without interactive prompts.
    """
    non_interactive = name is not None

    if not non_interactive and not stdin_is_tty():
        raise click.UsageError(
            "stdin is not a terminal. Pass -n/--name to run without prompts."
        )

    if name is not None:
        target_dir = os.path.join(path, slug or name.lower().replace(" ", "_"))
        if os.path.exists(target_dir):
            raise click.UsageError(f"{target_dir} already exists.")

    print_logo()

    console.print(
        "🚢 Unloading cargo... Setting up your integration at the dock.", style="bold"
    )

    extra_context = build_extra_context(
        is_private_integration=is_private_integration,
        name=name,
        slug=slug,
        description=description,
        full_name=full_name,
        email=email,
        is_us_region=is_us_region,
        port_client_id=port_client_id,
        port_client_secret=port_client_secret,
    )

    if non_interactive:
        with tempfile.TemporaryDirectory() as replay_dir:
            result = cookiecutter(
                f"{cli_root_path}/cookiecutter",
                output_dir=path,
                no_input=True,
                extra_context=extra_context,
                default_config={"replay_dir": replay_dir},
            )
    else:
        result = cookiecutter(
            f"{cli_root_path}/cookiecutter",
            output_dir=path,
            extra_context=extra_context,
        )

    name = result.split("/")[-1]

    final_private_integration = os.path.exists(os.path.join(result, "Dockerfile"))

    if not final_private_integration and (not non_interactive or add_vscode_entry):
        add_vscode_configuration(result, name)

    console.print(
        "\n🌊 Ahoy, Captain! Your project is ready to set sail into the vast ocean of possibilities!",
        style="bold",
    )
    console.print("Here are your next steps:\n", style="bold")
    console.print(
        f"⚓️ Install necessary packages: Run [bold][blue]cd {path}/{name} && make install && . .venv/bin/activate[/blue][/bold] to install all required packages for your project."
    )
    console.print(
        "⚓️ Set sail with [blue]Ocean[/blue]: Run [bold][blue]ocean sail[/blue][/bold] to run the project using Ocean."
    )
    if not final_private_integration:
        console.print(
            f"⚓️ Smooth sailing with [blue]Make[/blue]: Alternatively, you can run [bold][blue]make run {path}/{name}[/blue][/bold] to launch your project using Make."
        )
