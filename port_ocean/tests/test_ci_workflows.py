"""Gates on the CI workflows this repository relies on.

A matrix workflow that is absent from the change-detection list never runs, and
its `if: always()` aggregate job then reports success. That is a gate reporting
healthy having checked nothing, so the registration is asserted here.
"""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).parents[2] / ".github" / "workflows"


def schema_workflows() -> list[Path]:
    paths = sorted(WORKFLOWS.glob("*-schema.yml"))
    assert paths, f"no schema workflows under {WORKFLOWS}"
    return paths


@pytest.mark.parametrize("workflow", schema_workflows(), ids=lambda p: p.name)
def test_every_schema_workflow_is_registered_in_change_detection(
    workflow: Path,
) -> None:
    # Arrange
    detect = yaml.safe_load((WORKFLOWS / "detect-changes-matrix.yml").read_text())
    registered = yaml.dump(detect)

    # Assert
    assert f".github/workflows/{workflow.name}" in registered, (
        f"{workflow.name} is not listed in detect-changes-matrix.yml, so a PR "
        "touching only it leaves the matrix empty and the required job passes "
        "without having run"
    )


@pytest.mark.parametrize("workflow", schema_workflows(), ids=lambda p: p.name)
def test_every_schema_workflow_has_a_stable_required_job(workflow: Path) -> None:
    # Arrange
    parsed = yaml.safe_load(workflow.read_text())

    # Assert
    assert "required" in parsed["jobs"], f"{workflow.name} has no aggregate job"
    assert parsed["jobs"]["required"].get(
        "name"
    ), "the required job needs a stable name"
