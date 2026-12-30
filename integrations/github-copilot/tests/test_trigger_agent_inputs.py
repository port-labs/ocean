import json
from pathlib import Path
from typing import Any

import pytest

from actions.inputs import TriggerAgentInputs
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

SPEC = Path(__file__).parents[1] / ".port" / "spec.json"


def parse(**properties: Any) -> TriggerAgentInputs:
    return TriggerAgentInputs.from_execution_properties(
        {"repository": "repo", "prompt": "fix the bug", **properties}
    )


@pytest.mark.parametrize("name", ["repository", "prompt"])
@pytest.mark.parametrize("value", [None, "", "  "])
def test_blank_required_input_is_rejected(name: str, value: str | None) -> None:
    with pytest.raises(InvalidActionParametersError, match=f"{name}: "):
        parse(**{name: value})


@pytest.mark.parametrize(
    "value", ["owner/repo/extra", "owner/re po", "owner/repo?x=1", "/repo", "owner/"]
)
def test_invalid_repository_is_rejected(value: str) -> None:
    with pytest.raises(InvalidActionParametersError, match="repository: "):
        parse(repository=value)


@pytest.mark.parametrize(
    "value, default_owner, expected",
    [
        ("repo", "acme", ("acme", "repo")),
        (" other/my.repo_1-x ", "acme", ("other", "my.repo_1-x")),
        ("other/repo", None, ("other", "repo")),
    ],
)
def test_owner_and_name(
    value: str, default_owner: str | None, expected: tuple[str, str]
) -> None:
    assert parse(repository=value).owner_and_name(default_owner) == expected


def test_request_body_omits_blank_inputs() -> None:
    inputs = parse(model="", customAgent=None, baseRef="  ")

    assert inputs.to_request_body() == {
        "prompt": "fix the bug",
        "create_pull_request": False,
    }


def test_request_body_maps_every_input() -> None:
    inputs = parse(
        model="gpt-5", customAgent="reviewer", baseRef="dev", createPullRequest=True
    )

    assert inputs.to_request_body() == {
        "prompt": "fix the bug",
        "create_pull_request": True,
        "model": "gpt-5",
        "custom_agent": "reviewer",
        "base_ref": "dev",
    }


def test_spec_inputs_match_the_model() -> None:
    [action] = json.loads(SPEC.read_text())["actions"]
    fields = TriggerAgentInputs.model_fields

    assert [item["name"] for item in action["inputs"]] == list(fields)
    for item in action["inputs"]:
        field = fields[item["name"]]
        assert item["required"] == field.is_required()
        assert item.get("default") == (None if field.is_required() else field.default)
