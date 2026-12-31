from port_ocean.exceptions.execution_manager import ActionExecutionError


class CopilotStudioApiError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code

    @property
    def is_access_error(self) -> bool:
        """True when the environment/resource is not reachable with our identity (401/403/404)."""
        return self.status_code in (401, 403, 404)


class CopilotStudioActionError(ActionExecutionError):
    """A Copilot Studio action failed for a reason the user can act on."""
