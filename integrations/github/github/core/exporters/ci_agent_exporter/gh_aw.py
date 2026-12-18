"""GitHub Agentic Workflows (gh-aw).

A gh-aw workflow is written as ``.github/workflows/NAME.md`` and compiled to
``NAME.lock.yml``, which is the file GitHub Actions runs. One agent is emitted
per lock file, so the agent shares its identifier with the workflow and its
runs. The engine is read from the compiled file.
"""

from typing import Any

from github.core.exporters.ci_agent_exporter.constants import (
    GH_AW_ACTION_PREFIXES,
    GH_AW_AGENT_JOB,
    GH_AW_ENGINE_ENV,
    GH_AW_ENGINE_VENDORS,
)
from github.core.exporters.ci_agent_exporter.models import AgentDetails
from github.core.exporters.ci_agent_exporter.parsing import (
    as_dict,
    non_empty_str,
)

UNKNOWN_VENDOR = "unknown"


def _steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    steps = job.get("steps")
    return [as_dict(step) for step in steps] if isinstance(steps, list) else []


def _jobs(workflow: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(name): as_dict(job) for name, job in as_dict(workflow.get("jobs")).items()
    }


def is_gh_aw_uses(uses: Any) -> bool:
    return isinstance(uses, str) and uses.strip().lower().startswith(
        GH_AW_ACTION_PREFIXES
    )


def _engine_env(job: dict[str, Any]) -> str | None:
    for source in [job.get("env"), *(step.get("env") for step in _steps(job))]:
        engine = non_empty_str(as_dict(source).get(GH_AW_ENGINE_ENV))
        if engine:
            return engine
    return None


def is_gh_aw_workflow(workflow: dict[str, Any]) -> bool:
    """A compiled gh-aw workflow uses the gh-aw actions or sets the engine env."""
    for job in _jobs(workflow).values():
        if _engine_env(job) or any(is_gh_aw_uses(s.get("uses")) for s in _steps(job)):
            return True
    return False


def gh_aw_agent_job(workflow: dict[str, Any]) -> dict[str, Any]:
    """The job that runs the engine: ``agent`` by gh-aw convention."""
    jobs = _jobs(workflow)
    if GH_AW_AGENT_JOB in jobs:
        return jobs[GH_AW_AGENT_JOB]
    return next((job for job in jobs.values() if _engine_env(job)), {})


def gh_aw_vendor(engine: str | None) -> str:
    """Vendor of a gh-aw engine (``claude`` -> ``anthropic``)."""
    return GH_AW_ENGINE_VENDORS.get(engine or "", UNKNOWN_VENDOR)


def gh_aw_details(*, workflow: dict[str, Any]) -> AgentDetails:
    """Agent details of a compiled gh-aw workflow: the engine it runs."""
    engine = None
    for job in _jobs(workflow).values():
        engine = _engine_env(job)
        if engine:
            break
    return AgentDetails(engine=engine)
