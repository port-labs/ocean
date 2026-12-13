"""Read a committed ``configurations`` array, and say how it differs from a model.

Neither function decides whether a difference is safe for an existing
installation: that is a question about the previously published spec, and the
answer is not in either array.
"""

from typing import Any

from pydantic import TypeAdapter, ValidationError

from port_ocean.config.dynamic import SPEC_TYPES, SettingDependency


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
            # One rule for both paths: the shape SettingDependency enforces for
            # an author is the shape a committed spec has to have.
            try:
                TypeAdapter(SettingDependency).validate_python(dependency)
            except ValidationError as error:
                reasons = "; ".join(
                    f"{'.'.join(str(part) for part in detail['loc']) or 'when'}: "
                    f"{detail['msg']}"
                    for detail in error.errors()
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
