from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiobotocore.session import AioSession

from aws.auth.providers.assume_role_provider import AssumeRoleProvider
from aws.auth.providers.assume_role_with_web_identity_provider import (
    AssumeRoleWithWebIdentityProvider,
)
from aws.auth.providers.base import CredentialProvider
from aws.auth.providers.static_provider import StaticCredentialProvider

PROVIDER_CLASSES = [
    StaticCredentialProvider,
    AssumeRoleProvider,
    AssumeRoleWithWebIdentityProvider,
]

SESSION_KWARGS: dict[str, Any] = {
    "role_arn": "arn:aws:iam::123456789012:role/test-role",
}


def _build_provider(provider_cls: type[CredentialProvider]) -> CredentialProvider:
    return provider_cls(
        config={"account_role_arn": "arn:aws:iam::123456789012:role/test-role"}
    )


@pytest.mark.parametrize("provider_cls", PROVIDER_CLASSES)
class TestSharedDataLoader:
    """Per-account sessions must share one botocore data loader.

    botocore caches parsed service models on the session's data loader. Without
    sharing, every account session holds its own copy of the same models.
    """

    @pytest.mark.asyncio
    async def test_sessions_share_the_factory_session_loader(
        self, provider_cls: type[CredentialProvider]
    ) -> None:
        provider = _build_provider(provider_cls)
        credentials = [MagicMock(name="creds_a"), MagicMock(name="creds_b")]

        with patch.object(
            provider, "get_credentials", AsyncMock(side_effect=credentials)
        ):
            session_a = await provider.get_session(**SESSION_KWARGS)
            session_b = await provider.get_session(**SESSION_KWARGS)

        shared_loader = provider.aws_client_factory_session.get_component("data_loader")
        assert session_a.get_component("data_loader") is shared_loader
        assert session_b.get_component("data_loader") is shared_loader

    @pytest.mark.asyncio
    async def test_sessions_keep_their_own_credentials(
        self, provider_cls: type[CredentialProvider]
    ) -> None:
        provider = _build_provider(provider_cls)
        creds_a, creds_b = MagicMock(name="creds_a"), MagicMock(name="creds_b")

        with patch.object(
            provider, "get_credentials", AsyncMock(side_effect=[creds_a, creds_b])
        ):
            session_a = await provider.get_session(**SESSION_KWARGS)
            session_b = await provider.get_session(**SESSION_KWARGS)

        assert isinstance(session_a, AioSession)
        assert isinstance(session_b, AioSession)
        assert session_a is not session_b
        assert getattr(session_a, "_credentials") is creds_a
        assert getattr(session_b, "_credentials") is creds_b

    @pytest.mark.asyncio
    async def test_service_model_is_cached_once_across_sessions(
        self, provider_cls: type[CredentialProvider]
    ) -> None:
        provider = _build_provider(provider_cls)

        with patch.object(
            provider,
            "get_credentials",
            AsyncMock(side_effect=[MagicMock(), MagicMock()]),
        ):
            session_a = await provider.get_session(**SESSION_KWARGS)
            session_b = await provider.get_session(**SESSION_KWARGS)

        model_a = await session_a.get_service_model("s3")
        model_b = await session_b.get_service_model("s3")

        assert model_a.service_name == model_b.service_name == "s3"
        shared_loader = provider.aws_client_factory_session.get_component("data_loader")
        # The parsed model lives on the one shared loader, not on each session.
        assert shared_loader._cache
