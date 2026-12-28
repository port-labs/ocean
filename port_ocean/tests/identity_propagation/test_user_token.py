from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from port_ocean.exceptions.identity_propagation import UserAuthRequiredError
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.helpers.retry import RetryConfig, RetryTransport
from port_ocean.identity_propagation.user_token import set_user_token

URL = "https://api.example.com/items"


@pytest.fixture
def send() -> Generator[AsyncMock, None, None]:
    with (
        patch("port_ocean.helpers.async_client.ocean") as mock_ocean,
        patch(
            "port_ocean.helpers.async_client.resolve_verify_param", return_value=True
        ),
        patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request", AsyncMock()
        ) as send,
    ):
        mock_ocean.config.disable_ip_outbound_blocker = True
        yield send


def make_client() -> OceanAsyncClient:
    return OceanAsyncClient(
        retry_config=RetryConfig(
            max_attempts=1, base_delay=0, apply_sync_tier_jitter=False
        )
    )


@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_rejected_user_token_requires_user_auth_without_retrying(
    send: AsyncMock, method: str
) -> None:
    set_user_token("user-token")
    send.return_value = httpx.Response(401)

    async with make_client() as client:
        with pytest.raises(UserAuthRequiredError):
            await client.request(
                method, URL, headers={"Authorization": "Bearer user-token"}
            )

    send.assert_awaited_once()


@pytest.mark.parametrize(
    "status_code,token",
    [(403, "user-token"), (401, "integration-token")],
    ids=["user_lacks_permission", "integration_token_rejected"],
)
async def test_other_rejections_do_not_require_user_auth(
    send: AsyncMock, status_code: int, token: str
) -> None:
    set_user_token("user-token")
    send.return_value = httpx.Response(status_code)

    async with make_client() as client:
        response = await client.post(URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == status_code


async def test_clients_built_outside_a_user_run_use_the_plain_transport(
    send: AsyncMock,
) -> None:
    async with make_client() as client:
        assert isinstance(client._transport, RetryTransport)
        assert type(client._transport._wrapped_transport) is httpx.AsyncHTTPTransport
