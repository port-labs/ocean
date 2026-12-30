import pytest
from collections.abc import Iterator
from unittest.mock import MagicMock, mock_open, patch
from port_ocean.ocean import Ocean
from port_ocean.context.ocean import PortOceanContext
from port_ocean.config.settings import IntegrationConfiguration
from port_ocean.exceptions.identity_propagation import DuplicateOAuthProviderError
from port_ocean.identity_propagation.oauth_broker.providers import OAuth2Provider


@pytest.fixture
def mock_ocean() -> Ocean:
    with patch("port_ocean.ocean.Ocean.__init__", return_value=None):
        ocean_mock = Ocean()
        ocean_mock.config = MagicMock(spec=IntegrationConfiguration)
        # spec is built from the class, which does not expose pydantic fields.
        ocean_mock.config.identity_propagation = MagicMock(enabled=False)
        return ocean_mock


@pytest.fixture
def mock_ocean_with_integration_config() -> Ocean:
    with patch("port_ocean.ocean.Ocean.__init__", return_value=None):
        ocean_mock = Ocean()
        ocean_mock.config = MagicMock()
        ocean_mock.config.integration = MagicMock()
        ocean_mock.config.integration.config = {}
        return ocean_mock


def test_load_external_oauth_access_token_no_file(mock_ocean: Ocean) -> None:
    # Setup
    mock_ocean.config.oauth_access_token_file_path = None

    # Execute
    result = mock_ocean.load_external_oauth_access_token()

    # Assert
    assert result is None


def test_load_external_oauth_access_token_with_file(mock_ocean: Ocean) -> None:
    # Setup
    mock_ocean.config.oauth_access_token_file_path = "/path/to/token.txt"
    mock_file_content = "test_access_token"

    with patch("builtins.open", mock_open(read_data=mock_file_content)):
        # Execute
        result = mock_ocean.load_external_oauth_access_token()

        # Assert
        assert result == "test_access_token"


def test_load_external_oauth_access_token_with_empty_file(mock_ocean: Ocean) -> None:
    # Setup
    mock_ocean.config.oauth_access_token_file_path = "/path/to/token.txt"
    mock_file_content = ""

    with patch("builtins.open", mock_open(read_data=mock_file_content)):
        # Execute
        result = mock_ocean.load_external_oauth_access_token()

        # Assert
        assert result == ""


# route_prefix property tests
class TestRoutePrefix:
    @pytest.mark.parametrize(
        "path_prefix,expected",
        [
            ("my-prefix", "/my-prefix"),
            ("/my-prefix", "/my-prefix"),
            ("my-prefix/", "/my-prefix"),
            ("/my-prefix/", "/my-prefix"),
            ("", ""),
            (None, ""),
        ],
    )
    def test_route_prefix_normalizes_slashes(
        self, mock_ocean: Ocean, path_prefix: str | None, expected: str
    ) -> None:
        mock_ocean.config.path_prefix = path_prefix

        assert mock_ocean.route_prefix == expected


# initialize_app route registration tests
class TestInitializeAppRoutes:
    @pytest.mark.parametrize(
        "path_prefix,expected_integration_path,expected_metrics_path,expected_health_path",
        [
            (None, "/integration", "/metrics", "/health"),
            ("", "/integration", "/metrics", "/health"),
            (
                "my-prefix",
                "/my-prefix/integration",
                "/my-prefix/metrics",
                "/my-prefix/health",
            ),
            (
                "/my-prefix/",
                "/my-prefix/integration",
                "/my-prefix/metrics",
                "/my-prefix/health",
            ),
        ],
    )
    def test_initialize_app_registers_routes_with_correct_prefix(
        self,
        mock_ocean: Ocean,
        path_prefix: str | None,
        expected_integration_path: str,
        expected_metrics_path: str,
        expected_health_path: str,
    ) -> None:
        mock_ocean.config.path_prefix = path_prefix
        mock_ocean.fast_api_app = MagicMock()
        mock_ocean.integration_router = MagicMock()
        mock_ocean.metrics = MagicMock()
        mock_ocean.metrics.create_mertic_router.return_value = MagicMock()

        mock_ocean.initialize_app()

        calls = mock_ocean.fast_api_app.include_router.call_args_list
        assert calls[0].kwargs["prefix"] == expected_integration_path
        assert calls[1].kwargs["prefix"] == expected_metrics_path
        assert calls[2].kwargs["prefix"] == expected_health_path

    def test_initialize_app_does_not_register_oauth_routes_by_default(
        self, mock_ocean: Ocean
    ) -> None:
        mock_ocean.config.path_prefix = None
        mock_ocean.fast_api_app = MagicMock()
        mock_ocean.integration_router = MagicMock()
        mock_ocean.metrics = MagicMock()

        mock_ocean.initialize_app()

        prefixes = [
            call.kwargs["prefix"]
            for call in mock_ocean.fast_api_app.include_router.call_args_list
        ]
        assert prefixes == ["/integration", "/metrics", "/health"]

    def test_initialize_app_registers_oauth_routes_when_enabled(
        self, mock_ocean: Ocean, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mock_ocean.config.path_prefix = "my-prefix"
        mock_ocean.config.identity_propagation.enabled = True
        mock_ocean.fast_api_app = MagicMock()
        mock_ocean.integration_router = MagicMock()
        mock_ocean.metrics = MagicMock()

        # register_oauth_broker() reaches for the global `ocean` context rather than
        # the instance being initialized, so it needs to be pointed at our mock too.
        monkeypatch.setattr(
            "port_ocean.identity_propagation.oauth_broker.router.ocean",
            PortOceanContext(mock_ocean),
        )

        mock_ocean.initialize_app()

        prefixes = [
            call.kwargs["prefix"]
            for call in mock_ocean.fast_api_app.include_router.call_args_list
        ]
        assert prefixes[-1] == "/my-prefix/v1/oauth-broker"


class TestRegisterOAuthProvider:
    def _provider(self) -> OAuth2Provider:
        return OAuth2Provider(
            target="example-integration",
            authorize_url="https://idp.example.com/oauth/authorize",
            token_url="https://idp.example.com/oauth/token",
            client_id="id",
            client_secret="secret",
            scopes="read",
        )

    def test_ignores_registration_when_identity_propagation_disabled(
        self, mock_ocean: Ocean
    ) -> None:
        mock_ocean.config.identity_propagation.enabled = False
        mock_ocean.oauth_provider = None
        context = PortOceanContext(mock_ocean)

        context.register_oauth_provider(self._provider())

        assert mock_ocean.oauth_provider is None

    def test_registers_provider_when_identity_propagation_enabled(
        self, mock_ocean: Ocean
    ) -> None:
        mock_ocean.config.identity_propagation.enabled = True
        mock_ocean.oauth_provider = None
        context = PortOceanContext(mock_ocean)
        provider = self._provider()

        context.register_oauth_provider(provider)

        assert mock_ocean.oauth_provider is provider

    def test_rejects_a_second_provider(self, mock_ocean: Ocean) -> None:
        mock_ocean.config.identity_propagation.enabled = True
        mock_ocean.oauth_provider = self._provider()
        context = PortOceanContext(mock_ocean)

        with pytest.raises(DuplicateOAuthProviderError):
            context.register_oauth_provider(self._provider())


class TestRegisterActionExecutor:
    def test_skips_registration_when_should_run_actions_is_false(
        self, mock_ocean: Ocean
    ) -> None:
        mock_ocean.config.event_listener = MagicMock(
            type="ONCE", should_run_actions=False
        )
        mock_ocean.execution_manager = MagicMock()
        context = PortOceanContext(mock_ocean)

        context.register_action_executor(MagicMock())

        mock_ocean.execution_manager.register_executor.assert_not_called()

    def test_registers_on_webhooks_only_even_when_should_run_actions_is_false(
        self, mock_ocean: Ocean
    ) -> None:
        mock_ocean.config.event_listener = MagicMock(
            type="WEBHOOKS_ONLY", should_run_actions=False
        )
        mock_ocean.execution_manager = MagicMock()
        context = PortOceanContext(mock_ocean)
        executor = MagicMock()

        context.register_action_executor(executor)

        mock_ocean.execution_manager.register_executor.assert_called_once_with(executor)

    def test_registers_when_should_run_actions_is_true(self, mock_ocean: Ocean) -> None:
        mock_ocean.config.event_listener = MagicMock(
            type="POLLING", should_run_actions=True
        )
        mock_ocean.execution_manager = MagicMock()
        context = PortOceanContext(mock_ocean)
        executor = MagicMock()

        context.register_action_executor(executor)

        mock_ocean.execution_manager.register_executor.assert_called_once_with(executor)


class TestRegisterIntegrationActionExecutors:
    def test_registers_an_instance_of_each_listed_executor(
        self, mock_ocean: Ocean
    ) -> None:
        # Arrange
        class FirstExecutor:
            pass

        class SecondExecutor:
            pass

        mock_ocean.integration = MagicMock(
            action_executors=[FirstExecutor, SecondExecutor]
        )

        # Act
        with patch("port_ocean.ocean.ocean") as context:
            mock_ocean._register_integration_action_executors()

        # Assert
        registered = [
            call.args[0] for call in context.register_action_executor.call_args_list
        ]
        assert [type(executor) for executor in registered] == [
            FirstExecutor,
            SecondExecutor,
        ]

    def test_registers_nothing_when_no_executors_are_listed(
        self, mock_ocean: Ocean
    ) -> None:
        # Arrange
        mock_ocean.integration = MagicMock(action_executors=[])

        # Act
        with patch("port_ocean.ocean.ocean") as context:
            mock_ocean._register_integration_action_executors()

        # Assert
        context.register_action_executor.assert_not_called()


# base_url property tests
class TestBaseUrl:
    @pytest.mark.parametrize(
        "base_url,path_prefix,expected",
        [
            ("https://example.com", "my-prefix", "https://example.com/my-prefix"),
            ("https://example.com/", "my-prefix", "https://example.com/my-prefix"),
            ("https://example.com", "/my-prefix/", "https://example.com/my-prefix"),
            ("https://example.com/", "/my-prefix/", "https://example.com/my-prefix"),
            ("https://example.com", None, "https://example.com"),
            ("https://example.com/", None, "https://example.com/"),
        ],
    )
    def test_base_url_constructs_correct_url(
        self,
        mock_ocean_with_integration_config: Ocean,
        base_url: str,
        path_prefix: str | None,
        expected: str,
    ) -> None:
        mock_ocean_with_integration_config.config.base_url = base_url
        mock_ocean_with_integration_config.config.path_prefix = path_prefix

        assert mock_ocean_with_integration_config.base_url == expected


_MINIMAL_CONFIG = {
    "port": {"client_id": "id", "client_secret": "secret"},
    "integration": {"identifier": "test-integration", "type": "test"},
    "event_listener": {"type": "ONCE"},
}


@pytest.fixture
def fresh_ocean_context() -> Iterator[None]:
    """Let a test construct a real `Ocean`, then put the global state back."""
    import port_ocean.context.ocean as ocean_ctx
    import port_ocean.utils.signal as signal_module

    previous_context = ocean_ctx._port_ocean
    ocean_ctx._port_ocean = PortOceanContext(None)
    signal_module._signal_handler.push(signal_module.SignalHandler())
    try:
        yield
    finally:
        signal_module._signal_handler.pop()
        ocean_ctx._port_ocean = previous_context


@pytest.mark.usefixtures("fresh_ocean_context")
class TestDeprecatedDspSettings:
    """`processing_mode` and `lakehouse_enabled` are accepted but ignored."""

    @pytest.mark.parametrize("field", ["processing_mode", "lakehouse_enabled"])
    def test_fields_are_marked_deprecated(self, field: str) -> None:
        assert IntegrationConfiguration.model_fields[field].deprecated

    def test_construction_warns_with_the_overridden_names(self) -> None:
        with patch("port_ocean.core.integrations.mixins.utils.logger") as mock_logger:
            Ocean(
                config_override={
                    **_MINIMAL_CONFIG,
                    "processing_mode": "ocean-core",
                    "lakehouse_enabled": False,
                }
            )

        messages = [call.args[0] for call in mock_logger.warning.call_args_list]
        assert any(
            "processing_mode, lakehouse_enabled are deprecated and ignored" in message
            for message in messages
        )

    def test_construction_names_only_the_overridden_setting(self) -> None:
        with patch("port_ocean.core.integrations.mixins.utils.logger") as mock_logger:
            Ocean(config_override={**_MINIMAL_CONFIG, "lakehouse_enabled": False})

        messages = [call.args[0] for call in mock_logger.warning.call_args_list]
        assert any(
            "lakehouse_enabled is deprecated and ignored" in message
            and "processing_mode" not in message
            for message in messages
        )

    def test_construction_does_not_warn_with_defaults(self) -> None:
        with patch("port_ocean.core.integrations.mixins.utils.logger") as mock_logger:
            Ocean(config_override=_MINIMAL_CONFIG)

        mock_logger.warning.assert_not_called()
