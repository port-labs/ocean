import asyncio
from unittest.mock import AsyncMock, patch

from port_ocean.run import run


def test_run_starts_when_the_thread_has_no_event_loop() -> None:
    # Arrange
    # Python 3.14 no longer creates a loop for a thread that has none
    asyncio.set_event_loop(None)
    validate = AsyncMock()

    # Act
    with (
        patch("port_ocean.run.init_signal_handler"),
        patch("port_ocean.run.setup_logger"),
        patch("port_ocean.run.load_ocean_app"),
        patch("port_ocean.run.initialize_defaults"),
        patch("port_ocean.run.validate_integration_runtime", validate),
        patch("port_ocean.run.uvicorn.run") as serve,
    ):
        run()

    # Assert
    validate.assert_awaited_once()
    serve.assert_called_once()
