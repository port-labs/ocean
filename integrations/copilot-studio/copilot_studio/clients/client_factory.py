from typing import Any

from copilot_studio.clients.client_type import ClientType


def get_client(client_type: ClientType) -> Any:
    """The only place clients are built. Wired up together with auth."""
    raise NotImplementedError(f"No client is implemented for {client_type}")
