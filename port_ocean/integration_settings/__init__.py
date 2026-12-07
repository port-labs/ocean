"""Scaffolding and comparison for an integration's settings model.

Library code, kept out of ``port_ocean.cli.commands`` so that the Click group
there is only the command surface: these functions take and return data, and
are callable and testable without going through a CLI runner.
"""

from port_ocean.integration_settings.compare import committed_problems, differences
from port_ocean.integration_settings.scaffold import (
    build_model_from_source,
    render_model_source,
)

__all__ = [
    "build_model_from_source",
    "committed_problems",
    "differences",
    "render_model_source",
]
