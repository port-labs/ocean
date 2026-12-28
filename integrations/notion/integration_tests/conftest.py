import os
import sys
from collections.abc import Iterator

import pytest

INTEGRATION_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if INTEGRATION_PATH not in sys.path:
    sys.path.insert(0, INTEGRATION_PATH)


@pytest.fixture(autouse=True)
def _reset_client_cache() -> Iterator[None]:
    from notion.clients import client_factory

    client_factory._clients.clear()
    yield
    client_factory._clients.clear()
