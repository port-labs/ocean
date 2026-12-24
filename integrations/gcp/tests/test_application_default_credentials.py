import base64
import importlib
import json
import os
from typing import Any
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import port_ocean.context.ocean as ocean_module
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context
from port_ocean.core.integrations.mixins import EventsMixin
from port_ocean.exceptions.core import OceanAbortException

SERVICE_ACCOUNT_KEY = {
    "type": "service_account",
    "project_id": "sendbox-go",
    "client_email": "ocean@sendbox-go.iam.gserviceaccount.com",
    "token_uri": "https://oauth2.googleapis.com/token",
}
EXTERNAL_ACCOUNT_CONFIG = {
    "type": "external_account",
    "audience": "//iam.googleapis.com/projects/1/locations/global/workloadIdentityPools/p/providers/q",
    "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
    "token_url": "https://sts.googleapis.com/v1/token",
    "credential_source": {
        "file": "/var/run/secrets/eks.amazonaws.com/serviceaccount/token"
    },
}


def encode(credentials: dict[str, Any]) -> str:
    return base64.b64encode(json.dumps(credentials).encode()).decode()


def install_ocean_context(is_saas: bool, encoded_adc_configuration: str) -> None:
    mock_app = MagicMock()
    mock_app.is_saas.return_value = is_saas
    mock_app.config.integration.config = {
        "encoded_adc_configuration": encoded_adc_configuration,
        "search_all_resources_per_minute_quota": 100,
    }
    mock_app.integration = EventsMixin()
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)


@pytest.fixture(autouse=True)
def clean_state(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


def load_main() -> Any:
    import main

    return importlib.reload(main)


async def run_setup(is_saas: bool, encoded_adc_configuration: str) -> None:
    install_ocean_context(is_saas, encoded_adc_configuration)
    main = load_main()
    with patch.object(main, "signal_handler", new=MagicMock()):
        await main.setup_application_default_credentials()


def written_credentials() -> dict[str, Any]:
    with open(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]) as credentials_file:
        return json.load(credentials_file)


async def test_hosted_install_refuses_external_account_config() -> None:
    with pytest.raises(OceanAbortException, match="external_account"):
        await run_setup(
            is_saas=True, encoded_adc_configuration=encode(EXTERNAL_ACCOUNT_CONFIG)
        )

    assert "GOOGLE_APPLICATION_CREDENTIALS" not in os.environ


async def test_hosted_install_refuses_missing_credentials() -> None:
    with pytest.raises(OceanAbortException, match="encodedADCConfiguration"):
        await run_setup(is_saas=True, encoded_adc_configuration="")

    assert "GOOGLE_APPLICATION_CREDENTIALS" not in os.environ


async def test_hosted_install_accepts_service_account_key() -> None:
    await run_setup(is_saas=True, encoded_adc_configuration=encode(SERVICE_ACCOUNT_KEY))

    assert written_credentials() == SERVICE_ACCOUNT_KEY


async def test_self_hosted_install_keeps_accepting_external_account_config() -> None:
    await run_setup(
        is_saas=False, encoded_adc_configuration=encode(EXTERNAL_ACCOUNT_CONFIG)
    )

    assert written_credentials() == EXTERNAL_ACCOUNT_CONFIG
