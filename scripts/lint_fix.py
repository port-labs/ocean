#!/usr/bin/env python3
"""Black and Ruff --fix for staged Python paths (pre-commit fix-lint hook)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COOKIECUTTER_PREFIX = "port_ocean/cli/cookiecutter"


def _venv_path(name: str) -> str | None:
    candidate = REPO_ROOT / ".venv" / "bin" / name
    return str(candidate) if candidate.is_file() else None


def _run(cmd: list[str]) -> int:
    env = os.environ.copy()
    venv_bin = REPO_ROOT / ".venv" / "bin"
    if venv_bin.is_dir():
        env["PATH"] = f"{venv_bin}:{env.get('PATH', '')}"
    completed = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        env=env,
        check=False,
    )
    return completed.returncode


def _normalize_paths(raw: Sequence[str]) -> list[Path]:
    paths: list[Path] = []
    for item in raw:
        path = Path(item)
        if not path.is_absolute():
            path = REPO_ROOT / path
        try:
            rel = path.resolve().relative_to(REPO_ROOT.resolve())
        except ValueError:
            continue
        if rel.suffix != ".py" or rel.as_posix().startswith(COOKIECUTTER_PREFIX):
            continue
        paths.append(rel)
    return paths


def fix_files(paths: list[Path]) -> int:
    if not paths:
        return 0
    rel_paths = [p.as_posix() for p in paths]
    exit_code = _run(["black", *rel_paths])
    exit_code |= _run(["ruff", "check", "--fix", *rel_paths])
    return min(exit_code, 1)


def main() -> int:
    if _venv_path("black") is None or _venv_path("ruff") is None:
        print(
            "Ocean dev venv not found. Run `make install` from the repo root.",
            file=sys.stderr,
        )
        return 1
    return fix_files(_normalize_paths(sys.argv[1:]))


if __name__ == "__main__":
    sys.exit(main())
