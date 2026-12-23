import json
from pathlib import Path
from typing import Any

import pytest

from actions.inputs import TriggerAgentInputs
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

SPEC = Path(__file__).parents[1] / ".port" / "spec.json"
OPTIONAL_INPUTS = [
    name
    for name, field in TriggerAgentInputs.model_fields.items()
    if not field.is_required()
]


def parse(**properties: Any) -> TriggerAgentInputs:
    return TriggerAgentInputs.from_execution_properties(
        {"repository": "repo", "prompt": "fix the bug", **properties}
    )


@pytest.mark.parametrize("name", ["repository", "prompt"])
def test_missing_required_input_is_rejected(name: str) -> None:
    properties = {"repository": "repo", "prompt": "fix the bug"}
    del properties[name]

    with pytest.raises(InvalidActionParametersError, match=f"{name}: Field required"):
        TriggerAgentInputs.from_execution_properties(properties)


@pytest.mark.parametrize("name", ["repository", "prompt"])
@pytest.mark.parametrize("value", [None, "", "  \n "])
def test_blank_required_input_is_rejected(name: str, value: str | None) -> None:
    with pytest.raises(
        InvalidActionParametersError, match=f"{name}: a value is required"
    ):
        parse(**{name: value})


@pytest.mark.parametrize("name", OPTIONAL_INPUTS)
@pytest.mark.parametrize("value", [None, "", "  "])
def test_blank_optional_input_uses_the_default(name: str, value: str | None) -> None:
    default = TriggerAgentInputs.model_fields[name].default

    assert getattr(parse(**{name: value}), name) == default


@pytest.mark.parametrize(
    "value, expected",
    [
        ("repo", "repo"),
        (" my.repo_1-x ", "my.repo_1-x"),
        ("Owner/repo", "Owner/repo"),
        ({"identifier": "owner/repo", "title": "repo"}, "owner/repo"),
        ({"identifier": "repo"}, "repo"),
        ("https://github.com/owner/repo", "owner/repo"),
        ("http://github.com/owner/repo", "owner/repo"),
        ("https://www.github.com/owner/repo/", "owner/repo"),
        ("HTTPS://GitHub.com/owner/repo.git", "owner/repo"),
        ("https://github.com/owner/repo/tree/main", "owner/repo"),
        ("https://github.com/owner/repo?tab=readme#top", "owner/repo"),
        ("https://acme.ghe.com/owner/repo", "owner/repo"),
        ("github.com/owner/repo", "owner/repo"),
        ("www.github.com/owner/repo.git", "owner/repo"),
        ("git@github.com:owner/repo.git", "owner/repo"),
    ],
)
def test_repository_forms_are_normalized(value: object, expected: str) -> None:
    assert parse(repository=value).repository == expected


@pytest.mark.parametrize(
    "value",
    [
        "https://gitlab.com/owner/repo",
        "https://github.com.evil.com/owner/repo",
        "https://github.com@evil.com/owner/repo",
        "gitlab.com/owner/repo",
        "git@bitbucket.org:owner/repo.git",
    ],
)
def test_foreign_host_is_rejected(value: str) -> None:
    with pytest.raises(InvalidActionParametersError, match="is not a GitHub host"):
        parse(repository=value)


@pytest.mark.parametrize(
    "value",
    [
        "..",
        "owner/..",
        "../repo",
        "owner/.",
        "owner/repo/extra",
        "owner/re po",
        "owner/%2e%2e",
        "owner/repo?x=1",
        "owner/.git",
        "https://github.com/owner",
        "https://github.com/../repo",
        "github.com/owner",
        "ssh://github.com/owner/repo",
        {"title": "no identifier"},
    ],
)
def test_invalid_repository_is_rejected(value: object) -> None:
    with pytest.raises(InvalidActionParametersError, match="repository: "):
        parse(repository=value)


@pytest.mark.parametrize("value", ["repo", "Acme/repo", "acme/repo"])
def test_repository_name_of_the_organization(value: str) -> None:
    assert parse(repository=value).repository_name("ACME") == "repo"


def test_repository_of_another_owner_is_rejected() -> None:
    inputs = parse(repository="other/repo")

    with pytest.raises(InvalidActionParametersError) as error:
        inputs.repository_name("acme")

    assert "'other'" in str(error.value)
    assert "'acme'" in str(error.value)
    assert "githubOrganization" in str(error.value)


@pytest.mark.parametrize(
    "value",
    [
        "reviewer",
        "reviewer.agent.md",
        "reviewer.md",
        ".github/agents/reviewer.agent.md",
        "owner/repo/.github/agents/reviewer.agent.md",
        {"identifier": "owner/repo/.github/agents/reviewer.agent.md"},
    ],
)
def test_custom_agent_is_reduced_to_its_name(value: object) -> None:
    assert parse(customAgent=value).customAgent == "reviewer"


@pytest.mark.parametrize("value", [".agent.md", ".md", ".github/agents/"])
def test_custom_agent_without_a_name_is_rejected(value: str) -> None:
    with pytest.raises(
        InvalidActionParametersError, match="does not name a custom agent"
    ):
        parse(customAgent=value)


@pytest.mark.parametrize("value", [1, 6000, "90"])
def test_timeout_within_bounds(value: object) -> None:
    assert parse(timeoutSeconds=value).timeoutSeconds == float(str(value))


@pytest.mark.parametrize("value", [0, 6001, "soon"])
def test_timeout_out_of_bounds_is_rejected(value: object) -> None:
    with pytest.raises(InvalidActionParametersError, match="timeoutSeconds"):
        parse(timeoutSeconds=value)


def test_request_body_omits_unset_inputs() -> None:
    assert parse(model="", customAgent=None).to_request_body() == {
        "prompt": "fix the bug",
        "create_pull_request": False,
    }


def test_request_body_maps_every_input() -> None:
    inputs = parse(
        model="gpt-5",
        customAgent="reviewer.agent.md",
        baseRef="refs/heads/dev",
        createPullRequest=True,
        reportCompletion=True,
        timeoutSeconds=60,
    )

    assert inputs.to_request_body() == {
        "prompt": "fix the bug",
        "create_pull_request": True,
        "model": "gpt-5",
        "custom_agent": "reviewer",
        "base_ref": "refs/heads/dev",
    }


def test_spec_inputs_match_the_model() -> None:
    spec = json.loads(SPEC.read_text())
    assert spec["actionsProcessingEnabled"] is True
    [action] = spec["actions"]
    assert action["name"] == "trigger_agent"
    fields = TriggerAgentInputs.model_fields
    assert [item["name"] for item in action["inputs"]] == list(fields)

    types: dict[object, str] = {bool: "boolean", float: "number"}
    for item in action["inputs"]:
        field = fields[item["name"]]
        assert item["type"] == types.get(field.annotation, "string")
        assert item["required"] == field.is_required()
        assert item["title"] == field.title
        assert item["description"] == field.description
        expected = None if field.is_required() else field.default
        assert item.get("default") == expected
