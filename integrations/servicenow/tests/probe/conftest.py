from unittest.mock import AsyncMock, MagicMock
from typing import Any

import httpx
import pytest

from port_ocean.core.probe import ProbeContext


def batch_response(
    statuses: dict[str, int],
    unserviced: list[str] | None = None,
    *,
    status_code: int = 200,
) -> httpx.Response:
    request = httpx.Request(
        "POST", "https://test-instance.service-now.com/api/now/v1/batch"
    )
    return httpx.Response(
        status_code,
        request=request,
        json={
            "batch_request_id": "port-ocean-probe",
            "serviced_requests": [
                {"id": table, "status_code": code} for table, code in statuses.items()
            ],
            "unserviced_requests": unserviced or [],
        },
    )


def table_response(status_code: int) -> httpx.Response:
    request = httpx.Request(
        "GET", "https://test-instance.service-now.com/api/now/table/incident"
    )
    body: dict[str, Any] = {"result": []} if status_code == 200 else {}
    return httpx.Response(status_code, request=request, json=body)


def http_status_error(status_code: int) -> httpx.HTTPStatusError:
    request = httpx.Request(
        "POST", "https://test-instance.service-now.com/oauth_token.do"
    )
    return httpx.HTTPStatusError(
        f"HTTP {status_code}",
        request=request,
        response=httpx.Response(status_code, request=request),
    )


@pytest.fixture
def probe_context() -> ProbeContext:
    context = ProbeContext()
    context.reporter = MagicMock()
    context.reporter.report = AsyncMock()
    return context


@pytest.fixture
def probe_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    client.servicenow_url = "https://test-instance.service-now.com"
    client.send_probe_request = AsyncMock()
    monkeypatch.setattr("probe.probe.initialize_client", lambda **kwargs: client)
    return client
