import httpx
import pytest

from port_ocean.integration_testing.port_mock import PortMockResponder


@pytest.mark.asyncio
async def test_port_mock_captures_lakehouse_raw_batches() -> None:
    mock = PortMockResponder(mapping_config={"resources": []})
    batch = {"kind": "repo", "data": [{"items": [{"id": 1}], "metadata": {}}]}

    async with httpx.AsyncClient(transport=mock.transport) as client:
        response = await client.post(
            "http://localhost:5555/ingest/test/lake/write/integration-type/t"
            "/integration/test-integration/sync/abc",
            json=batch,
        )

    assert response.status_code == 200
    assert mock.raw_batches == [batch]


@pytest.mark.asyncio
async def test_port_mock_accepts_lifecycle_calls() -> None:
    mock = PortMockResponder(mapping_config={"resources": []})

    async with httpx.AsyncClient(transport=mock.transport) as client:
        post = await client.post(
            "http://localhost:5555/v1/lifecycle/abc", json={"status": "started"}
        )
        get = await client.get("http://localhost:5555/v1/lifecycle/abc")

    assert post.status_code == 200
    assert get.json()["status"] == "running"


@pytest.mark.asyncio
async def test_port_mock_records_lifecycle_notifications() -> None:
    mock = PortMockResponder(mapping_config={"resources": []})

    async with httpx.AsyncClient(transport=mock.transport) as client:
        await client.post(
            "http://localhost:5555/v1/lifecycle/abc/kind",
            json={"status": "failed", "kind_identifier": "repo"},
        )

    assert mock.lifecycle_events == [{"status": "failed", "kind_identifier": "repo"}]


@pytest.mark.asyncio
async def test_port_mock_records_the_path_of_each_lifecycle_notification() -> None:
    mock = PortMockResponder(mapping_config={"resources": []})

    async with httpx.AsyncClient(transport=mock.transport) as client:
        await client.post("http://localhost:5555/v1/lifecycle/abc", json={"s": 1})
        await client.post("http://localhost:5555/v1/lifecycle/abc/kind", json={"s": 2})

    assert [path for path, _ in mock.lifecycle_requests] == [
        "/v1/lifecycle/abc",
        "/v1/lifecycle/abc/kind",
    ]


@pytest.mark.asyncio
async def test_port_mock_reports_the_configured_lifecycle_status() -> None:
    mock = PortMockResponder(mapping_config={"resources": []})
    mock.lifecycle_status = "aborted"

    async with httpx.AsyncClient(transport=mock.transport) as client:
        get = await client.get("http://localhost:5555/v1/lifecycle/abc")

    assert get.json()["status"] == "aborted"
