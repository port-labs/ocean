from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from port_ocean.core.probe import ProbeContext

from clients.pagerduty import PagerDutyClient

BASE_URL = "https://api.pagerduty.com"
ALL_KINDS = [
    "services",
    "incidents",
    "schedules",
    "oncalls",
    "escalation_policies",
]


def http_status_error(status_code: int, endpoint: str = "services") -> Exception:
    request = httpx.Request("GET", f"{BASE_URL}/{endpoint}")
    return httpx.HTTPStatusError(
        f"HTTP {status_code}",
        request=request,
        response=httpx.Response(status_code, request=request),
    )


def request_error() -> Exception:
    return httpx.ConnectError(
        "connection failed", request=httpx.Request("GET", f"{BASE_URL}/services")
    )


@pytest.fixture
def probe_context() -> ProbeContext:
    context = ProbeContext()
    context.reporter = MagicMock()
    context.reporter.report = AsyncMock()
    context.available_kinds = list(ALL_KINDS)
    return context


@pytest.fixture
def set_client(monkeypatch: pytest.MonkeyPatch) -> Any:
    def _set(outcomes: dict[str, Exception | None]) -> AsyncMock:
        async def check_read_access(endpoint: str) -> None:
            outcome = outcomes.get(endpoint)
            if outcome is not None:
                raise outcome

        mock = AsyncMock(side_effect=check_read_access)
        client = MagicMock(spec=PagerDutyClient)
        client.check_read_access = mock
        monkeypatch.setattr(PagerDutyClient, "from_ocean_configuration", lambda: client)
        return mock

    return _set
