"""Tests for UpdateRepoExternalCustomPropertiesExecutor."""

from typing import Any
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from github.actions.external_custom_properties.update_repo_external_custom_properties_executor import (
    UpdateRepoExternalCustomPropertiesExecutor,
)
from github.actions.external_custom_properties.utils import ExternalPropertyGithubValue
from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from port_ocean.exceptions.execution_manager import ActionExecutionError
from port_ocean.exceptions.identity_propagation import UserAuthRequiredError
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
)


def make_run(execution_properties: dict[str, Any]) -> ActionRun:
    return ActionRun(
        id="run-123",
        status=RunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier="update_repo_external_custom_properties"),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationActionType="update_repo_external_custom_properties",
            integrationActionExecutionProperties=execution_properties,
        ),
    )


class TestExternalPropertyGithubValue:
    def test_string_value(self) -> None:
        assert ExternalPropertyGithubValue(
            property_name="lifecycle", value="Deprecated"
        ).dict() == {"property_name": "lifecycle", "value": "Deprecated"}

    def test_none_value(self) -> None:
        assert ExternalPropertyGithubValue(property_name="prop", value=None).dict() == {
            "property_name": "prop",
            "value": None,
        }

    def test_empty_string_becomes_none(self) -> None:
        assert ExternalPropertyGithubValue(property_name="prop", value="").dict() == {
            "property_name": "prop",
            "value": None,
        }

    def test_non_string_value_coerced_to_str(self) -> None:
        assert ExternalPropertyGithubValue.parse_obj(
            {"property_name": "count", "value": 42}
        ).dict() == {
            "property_name": "count",
            "value": "42",
        }
        assert ExternalPropertyGithubValue.parse_obj(
            {"property_name": "active", "value": True}
        ).dict() == {
            "property_name": "active",
            "value": "True",
        }


@pytest.fixture
def mock_rest_client() -> MagicMock:
    client = MagicMock()
    client.base_url = "https://api.github.com"
    client.make_request = AsyncMock()
    client.get_rate_limit_status = MagicMock(return_value=None)
    return client


@pytest.fixture
def mock_port_client() -> MagicMock:
    pc = MagicMock()
    pc.post_run_log = AsyncMock()
    pc.report_run_completed = AsyncMock()
    return pc


@pytest.fixture
def executor(
    mock_rest_client: MagicMock,
) -> Generator[UpdateRepoExternalCustomPropertiesExecutor, None, None]:
    with patch(
        "github.actions.external_custom_properties.abstract_executor.create_github_client_for_org",
        new=AsyncMock(return_value=mock_rest_client),
    ):
        yield UpdateRepoExternalCustomPropertiesExecutor()


class TestUpdateRepoExternalCustomPropertiesExecutor:
    @pytest.mark.asyncio
    async def test_happy_path(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                "org": "port-labs",
                "repo": "ocean",
                "externalPropertiesMapping": {"lifecycle": "Deprecated"},
            }
        )

        with patch(
            "github.actions.external_custom_properties.update_repo_external_custom_properties_executor.ocean"
        ) as mock_ocean:
            mock_ocean.port_client = mock_port_client
            await executor.execute(run)

        mock_rest_client.make_request.assert_awaited_once()
        call_kwargs = mock_rest_client.make_request.call_args
        assert "orgs/port-labs/properties/installations/values" in call_kwargs.args[0]
        assert call_kwargs.kwargs["method"] == "PATCH"
        json_data = call_kwargs.kwargs["json_data"]
        assert json_data["repository_names"] == ["ocean"]
        assert json_data["properties"] == [
            {"property_name": "lifecycle", "value": "Deprecated"}
        ]

        mock_port_client.report_run_completed.assert_awaited_once_with(
            run,
            success=True,
            message="Updated 1 external custom properties on port-labs/ocean.",
        )

    @pytest.mark.asyncio
    async def test_empty_mapping_fails(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                "org": "port-labs",
                "repo": "ocean",
                "externalPropertiesMapping": {},
            }
        )

        with pytest.raises(
            InvalidActionParametersError,
            match="externalPropertiesMapping is required and must not be empty",
        ):
            with patch(
                "github.actions.external_custom_properties.update_repo_external_custom_properties_executor.ocean"
            ) as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

        mock_rest_client.make_request.assert_not_awaited()
        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_mapping_fails(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({"org": "port-labs", "repo": "ocean"})

        with pytest.raises(
            InvalidActionParametersError,
            match="externalPropertiesMapping is required and must not be empty",
        ):
            with patch(
                "github.actions.external_custom_properties.update_repo_external_custom_properties_executor.ocean"
            ) as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

        mock_rest_client.make_request.assert_not_awaited()
        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_org_fails(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                "repo": "ocean",
                "externalPropertiesMapping": {"lifecycle": "Deprecated"},
            }
        )

        with pytest.raises(
            InvalidActionParametersError, match="org and repo are required"
        ):
            with patch(
                "github.actions.external_custom_properties.update_repo_external_custom_properties_executor.ocean"
            ) as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

        mock_rest_client.make_request.assert_not_awaited()
        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_repo_fails(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                "org": "port-labs",
                "externalPropertiesMapping": {"lifecycle": "Deprecated"},
            }
        )

        with pytest.raises(
            InvalidActionParametersError, match="org and repo are required"
        ):
            with patch(
                "github.actions.external_custom_properties.update_repo_external_custom_properties_executor.ocean"
            ) as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

        mock_rest_client.make_request.assert_not_awaited()
        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_user_auth_required_is_not_reported_as_a_failure(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
    ) -> None:
        mock_rest_client.make_request.side_effect = UserAuthRequiredError()

        with pytest.raises(UserAuthRequiredError):
            await executor.execute(
                make_run(
                    {
                        "org": "port-labs",
                        "repo": "ocean",
                        "externalPropertiesMapping": {"tier": "1"},
                    }
                )
            )

    @pytest.mark.asyncio
    async def test_github_http_error_raises(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                "org": "port-labs",
                "repo": "ocean",
                "externalPropertiesMapping": {"tier": "1"},
            }
        )

        request = httpx.Request(
            "PATCH", "https://api.github.com/orgs/port-labs/properties/external/values"
        )
        response = httpx.Response(
            422, json={"message": "Unprocessable Entity"}, request=request
        )
        mock_rest_client.make_request.side_effect = httpx.HTTPStatusError(
            "422", request=request, response=response
        )

        with pytest.raises(Exception, match="Unprocessable Entity"):
            with patch(
                "github.actions.external_custom_properties.update_repo_external_custom_properties_executor.ocean"
            ) as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

    @pytest.mark.asyncio
    async def test_github_http_error_with_non_json_body_raises(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                "org": "port-labs",
                "repo": "ocean",
                "externalPropertiesMapping": {"tier": "1"},
            }
        )

        request = httpx.Request(
            "PATCH", "https://api.github.com/orgs/port-labs/properties/external/values"
        )
        response = httpx.Response(
            502,
            text="Bad Gateway",
            headers={"content-type": "application/json; charset=utf-8"},
            request=request,
        )
        mock_rest_client.make_request.side_effect = httpx.HTTPStatusError(
            "502", request=request, response=response
        )

        with pytest.raises(ActionExecutionError, match="Bad Gateway"):
            with patch(
                "github.actions.external_custom_properties.update_repo_external_custom_properties_executor.ocean"
            ) as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

    @pytest.mark.asyncio
    async def test_forbidden_raises_missing_permission_error(
        self,
        executor: UpdateRepoExternalCustomPropertiesExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                "org": "port-labs",
                "repo": "ocean",
                "externalPropertiesMapping": {"tier": "1"},
            }
        )
        request = httpx.Request(
            "PATCH", "https://api.github.com/orgs/port-labs/properties/external/values"
        )
        response = httpx.Response(403, json={"message": "Forbidden"}, request=request)
        mock_rest_client.make_request.side_effect = httpx.HTTPStatusError(
            "403", request=request, response=response
        )

        with pytest.raises(
            ActionExecutionError, match="external custom properties write"
        ):
            with patch(
                "github.actions.external_custom_properties.update_repo_external_custom_properties_executor.ocean"
            ) as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

    @pytest.mark.asyncio
    async def test_partition_key(
        self, executor: UpdateRepoExternalCustomPropertiesExecutor
    ) -> None:
        run = make_run({"org": "port-labs", "repo": "ocean"})
        assert await executor._get_partition_key(run) == "port-labs/ocean"

    def test_action_name(
        self, executor: UpdateRepoExternalCustomPropertiesExecutor
    ) -> None:
        assert executor.ACTION_NAME == "update_repo_external_custom_properties"
