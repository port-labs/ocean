"""GitHub Agentic Workflows (gh-aw).

A gh-aw workflow is written as ``.github/workflows/NAME.md`` (frontmatter is
the config, the body is the prompt) and compiled to ``NAME.lock.yml``, which
is the file GitHub Actions runs. One agent is emitted per lock file, so the
agent shares its identifier with the workflow and its runs; the Markdown
source, when present, adds the prompt, engine, model, tools and outputs.

Detection starts from the lock file only. A ``.md`` source whose lock file is
not committed is not an agent: nothing runs until ``gh aw compile`` output is
committed, and the ``.md`` is read only to enrich an agent found from its lock
file.
"""

from typing import Any

from loguru import logger
from ruamel.yaml.error import YAMLError

from github.core.exporters.ci_agent_exporter.constants import (
    GH_AW_ACTION_PREFIXES,
    GH_AW_AGENT_JOB,
    GH_AW_DEFAULT_ENGINE,
    GH_AW_ENGINE_ENV,
    GH_AW_ENGINE_VENDORS,
    GH_AW_LOCK_SUFFIX,
)
from github.core.exporters.ci_agent_exporter.models import AgentDetails
from github.core.exporters.ci_agent_exporter.parsing import (
    as_dict,
    non_empty_str,
    parse_markdown_frontmatter,
    truncate,
)

UNKNOWN_VENDOR = "unknown"
# ``safe-outputs`` keys that configure the outputs instead of naming one
# (gh-aw reference, "Global Configuration Options").
_SAFE_OUTPUT_SETTINGS = frozenset(
    {
        "allow-full-history-fetch",
        "allowed-domains",
        "allowed-github-references",
        "app",
        "authorization",
        "concurrency-group",
        "env",
        "environment",
        "failure-issue-repo",
        "github-app",
        "github-token",
        "group-reports",
        "max-bot-mentions",
        "max-patch-size",
        "mentions",
        "messages",
        "needs",
        "report-failure-as-issue",
        "report-issues",
        "require-agent-success",
        "runs-on",
        "staged",
        "threat-detection",
    }
)
# Containers of custom outputs: their keys are the output names.
_SAFE_OUTPUT_GROUPS = frozenset({"jobs", "actions"})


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


def gh_aw_source_path(lock_path: str) -> str | None:
    """``x.lock.yml`` -> ``x.md``; None for a file that is not a lock file."""
    if not lock_path.endswith(GH_AW_LOCK_SUFFIX):
        return None
    return lock_path[: -len(GH_AW_LOCK_SUFFIX)] + ".md"


def gh_aw_agent_job(workflow: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """The job id and job that run the engine: ``agent`` by gh-aw convention."""
    jobs = _jobs(workflow)
    if GH_AW_AGENT_JOB in jobs:
        return GH_AW_AGENT_JOB, jobs[GH_AW_AGENT_JOB]
    return next(
        ((job_id, job) for job_id, job in jobs.items() if _engine_env(job)),
        (None, {}),
    )


def _names(value: Any) -> list[str]:
    """Names from a frontmatter map (its keys) or list (strings or ``name:``)."""
    if isinstance(value, dict):
        return [str(key) for key in value]
    if isinstance(value, list):
        names = []
        for item in value:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and non_empty_str(item.get("name")):
                names.append(item["name"])
        return names
    if isinstance(value, str) and value.strip():
        return [value]
    return []


def _safe_outputs(value: Any) -> list[str]:
    """Output names from ``safe-outputs``, without its settings; custom
    ``jobs`` and ``actions`` count by their own names."""
    if not isinstance(value, dict):
        return _names(value)
    outputs: list[str] = []
    for key, config in value.items():
        name = str(key)
        if name in _SAFE_OUTPUT_GROUPS:
            outputs.extend(_names(config))
        elif name not in _SAFE_OUTPUT_SETTINGS:
            outputs.append(name)
    return outputs


def gh_aw_vendor(engine: str | None) -> str:
    """Vendor of a gh-aw engine (``claude`` -> ``anthropic``)."""
    return GH_AW_ENGINE_VENDORS.get(engine or "", UNKNOWN_VENDOR)


def gh_aw_details(
    *, workflow: dict[str, Any], source_path: str | None, source: str | None
) -> AgentDetails:
    """Agent details from the lock file, completed by its Markdown source."""
    engine = None
    for job in _jobs(workflow).values():
        engine = _engine_env(job)
        if engine:
            break

    frontmatter: dict[str, Any] | None = None
    body = ""
    if source is not None:
        try:
            frontmatter, body = parse_markdown_frontmatter(source)
        except YAMLError as exc:
            logger.warning(f"Failed to parse gh-aw source {source_path}: {exc}")

    if frontmatter is None:
        return AgentDetails(engine=engine)

    raw_engine = frontmatter.get("engine")
    engine_config = as_dict(raw_engine)
    model = engine_config.get("model")
    version = engine_config.get("version")
    return AgentDetails(
        # The compiled lock file wins over the source for the engine.
        engine=engine
        or non_empty_str(raw_engine)
        or non_empty_str(engine_config.get("id"))
        or GH_AW_DEFAULT_ENGINE,
        source_path=source_path,
        model=str(model) if model else None,
        version=str(version) if version else None,
        prompt=truncate(body) if body.strip() else None,
        allowed_tools=_names(frontmatter.get("tools")),
        declared_mcp_servers=_names(frontmatter.get("mcp-servers")),
        declared_skills=_names(frontmatter.get("skills")),
        safe_outputs=_safe_outputs(frontmatter.get("safe-outputs")),
    )
