"""Render a settings model from a committed ``configurations`` array.

Dev-time only: it imports black and emits Python source, so it stays out of
``port_ocean.config``, which every integration imports at startup.
"""

import keyword
import re
from typing import Any

from humps import decamelize

from port_ocean.config.dynamic import SPEC_KEYS, SPEC_TYPES

try:
    import black
except ImportError:  # pragma: no cover - black is a dev dependency
    black = None  # type: ignore[assignment]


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
