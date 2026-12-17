from pathlib import PurePosixPath

from github.core.exporters.ci_agent_exporter.constants import COPILOT_PROFILE_DIR_NAME


def is_workflow_path(path: str) -> bool:
    return path.endswith((".yml", ".yaml"))


def is_copilot_profile_path(path: str) -> bool:
    return (
        path.endswith(".md")
        and PurePosixPath(path).parent.name == COPILOT_PROFILE_DIR_NAME
    )
