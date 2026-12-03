from port_ocean.exceptions.execution_manager import ActionExecutionError


class PlainActionError(ActionExecutionError):
    """Raised at the action boundary when a Plain operation fails."""

    DEFAULT_STATUS_LABEL = "Plain failed"
