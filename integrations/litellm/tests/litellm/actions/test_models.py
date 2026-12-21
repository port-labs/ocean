import httpx
import pytest

from litellm.actions.models import AgentConfigInput, LiteLLMAgentDetail
from litellm.actions.trigger_agent_executor import (
    DEFAULT_TIMEOUT_SECONDS,
    TriggerAgentInputs,
)
from litellm.actions.utils import entity_id_or_none, optional_str_or_none
from litellm.helpers.exceptions import LitellmActionError


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("agent-1", "agent-1"),
        ("  agent-1 ", "agent-1"),
        ({"identifier": "agent-1", "title": "Helpdesk"}, "agent-1"),
        ("   ", None),
        (None, None),
        ({"title": "no identifier"}, None),
        (42, None),
    ],
)
def test_entity_id_or_none_matches_the_input_type(
    value: object, expected: str | None
) -> None:
    assert entity_id_or_none(value) == expected


def test_optional_str_or_none_treats_blank_as_none() -> None:
    assert optional_str_or_none("  ctx ") == "ctx"
    assert optional_str_or_none("  ") is None
    assert optional_str_or_none(None) is None


def test_null_and_blank_inputs_take_their_defaults() -> None:
    inputs = TriggerAgentInputs.from_execution_properties(
        {
            "agentId": "a",
            "prompt": "p",
            "contextId": "  ",
            "taskId": None,
            "timeoutSeconds": None,
            "reportCompletion": None,
        }
    )
    assert inputs.contextId is None
    assert inputs.taskId is None
    assert inputs.timeoutSeconds == DEFAULT_TIMEOUT_SECONDS
    assert inputs.reportCompletion is False


def test_config_fields_keep_only_what_the_run_set() -> None:
    config = AgentConfigInput.model_validate({"rpm_limit": 5, "tpm_limit": None})
    assert config.fields() == {"rpm_limit": 5, "tpm_limit": None}
    assert config.model_fields_set == {"rpm_limit", "tpm_limit"}


def test_agent_detail_reads_null_fields_as_empty() -> None:
    agent = LiteLLMAgentDetail.model_validate(
        {
            "agent_id": "a",
            "agent_card_params": None,
            "litellm_params": None,
            "object_permission": {"mcp_servers": None},
        }
    )
    assert agent.agent_card_params == {}
    assert agent.litellm_params == {}
    assert agent.mcp_servers == []


def _status_error(status: int, **kwargs: object) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "http://litellm.test/v1/agents")
    response = httpx.Response(status, request=request, **kwargs)  # type: ignore[arg-type]
    return httpx.HTTPStatusError("failed", request=request, response=response)


@pytest.mark.parametrize(
    ("response", "detail"),
    [
        ({"json": {"detail": "Agent not found"}}, "HTTP 404: Agent not found"),
        (
            {"json": {"error": {"message": "bad key", "type": "auth"}}},
            "HTTP 404: bad key",
        ),
        ({"json": {"error": "plain error"}}, "HTTP 404: plain error"),
        ({"json": {"detail": {"error": "nested"}}}, 'HTTP 404: {"error": "nested"}'),
        ({"text": "gateway down"}, "HTTP 404: gateway down"),
        ({"text": ""}, "HTTP 404"),
    ],
)
def test_error_bodies_give_the_proxy_reason(
    response: dict[str, object], detail: str
) -> None:
    error = LitellmActionError.from_error(_status_error(404, **response), "Failed")
    assert str(error) == f"Failed: {detail}"


def test_validation_issues_name_fields_without_their_values() -> None:
    body = {
        "detail": [
            {"loc": ["body", "rpm_limit"], "msg": "not an int", "input": "secret"},
            {"loc": [], "msg": "bad body"},
        ]
    }
    error = LitellmActionError.from_error(_status_error(422, json=body), "Failed")
    assert str(error) == "Failed: HTTP 422: rpm_limit: not an int; bad body"
