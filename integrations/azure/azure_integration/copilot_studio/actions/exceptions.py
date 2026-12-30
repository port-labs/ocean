from port_ocean.exceptions.execution_manager import ActionExecutionError


class CopilotStudioActionError(ActionExecutionError):
    """A Copilot Studio action failed for a reason the user can act on."""
