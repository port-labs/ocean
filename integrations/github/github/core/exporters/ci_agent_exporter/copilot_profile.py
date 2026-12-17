from pathlib import PurePosixPath
from typing import Any

from loguru import logger
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from github.core.exporters.ci_agent_exporter.constants import (
    COPILOT_PROFILE_PROVIDER,
    COPILOT_PROFILE_VENDOR,
    COPILOT_SETUP_STEPS_PATH,
)
from github.core.exporters.ci_agent_exporter.models import CiAgent, CopilotSetupSteps
from github.core.exporters.ci_agent_exporter.parsing import (
    non_empty_str,
    parse_markdown_frontmatter,
    string_list,
    truncate,
)


def parse_copilot_setup_steps(content: Any) -> CopilotSetupSteps:
    """Read ``runs-on`` and ``timeout-minutes`` of the ``copilot-setup-steps`` job.

    A missing or unreadable file yields empty settings.
    """
    parsed = content
    if isinstance(content, str):
        try:
            parsed = YAML(typ="safe").load(content)
        except YAMLError as exc:
            logger.warning(f"Failed to parse {COPILOT_SETUP_STEPS_PATH}: {exc}")
            return CopilotSetupSteps()
    return CopilotSetupSteps.from_workflow_yaml(parsed)


def _profile_name(path: str) -> str:
    name = PurePosixPath(path).name
    for suffix in (".agent.md", ".md"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def detect_copilot_profile(
    *,
    path: str,
    content: Any,
    repo_full_name: str,
    blob_sha: str | None = None,
    setup_steps: CopilotSetupSteps | None = None,
) -> CiAgent | None:
    """Detect a Copilot custom agent profile (``.github/agents/NAME.agent.md``).

    A profile needs a frontmatter ``description``, so a plain markdown file
    in an agents folder (a README, for example) is not a profile. Only a file
    that opens a frontmatter block with broken YAML is returned as
    ``unconfirmed``, since it is most likely a profile with a typo.

    ``setup_steps`` is the repo-wide runner and timeout of the Copilot coding
    agent; it is copied onto the agent.
    """
    if not isinstance(content, str):
        return None

    steps = setup_steps or CopilotSetupSteps()

    base: dict[str, Any] = {
        "identifier": f"{repo_full_name}/{path}",
        "path": path,
        "provider": COPILOT_PROFILE_PROVIDER,
        "vendor": COPILOT_PROFILE_VENDOR,
        "blob_sha": blob_sha,
        "runs_on": steps.runs_on,
        "timeout_minutes": steps.timeout_minutes,
    }

    try:
        frontmatter, body = parse_markdown_frontmatter(content)
    except YAMLError as exc:
        logger.warning(f"Failed to parse agent profile frontmatter in {path}: {exc}")
        return CiAgent(**base, name=_profile_name(path), detection="unconfirmed")

    if frontmatter is None or not non_empty_str(frontmatter.get("description")):
        return None

    model = frontmatter.get("model")
    mcp_servers = frontmatter.get("mcp-servers")
    return CiAgent(
        **base,
        name=non_empty_str(frontmatter.get("name")) or _profile_name(path),
        model=str(model) if model else None,
        prompt=truncate(body) if body.strip() else None,
        allowed_tools=string_list(frontmatter.get("tools")),
        declared_mcp_servers=(
            sorted(mcp_servers) if isinstance(mcp_servers, dict) else []
        ),
    )
