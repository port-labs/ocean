"""The default mapping's own expressions, run against the shipped examples.

Three of them carry logic that no other test reaches: the project-form rewrite on the
agent's MCP relation, the userinfo strip on interface origins, and the publisher
exclusion on skills. Reverting any of those to its naive form leaves the rest of the
suite green, so they are exercised here the way `plain/tests/test_port_app_config.py`
does it.
"""

import json
from pathlib import Path
from typing import Any

import jq  # type: ignore[import-not-found]
import pytest
import yaml  # type: ignore[import-untyped]

RESOURCES = Path(".port/resources")
EXAMPLES = Path(".port/examples")


def _mappings() -> dict[str, Any]:
    config = yaml.safe_load((RESOURCES / "port-app-config.yaml").read_text())
    return {r["kind"]: r for r in config["resources"]}


def _apply(expression: str, data: Any) -> Any:
    return jq.compile(expression).input_value(data).first()


def _relation(kind: str, name: str) -> str:
    return str(_mappings()[kind]["port"]["entity"]["mappings"]["relations"][name])


def _property(kind: str, name: str) -> str:
    return str(_mappings()[kind]["port"]["entity"]["mappings"]["properties"][name])


def _example(kind: str) -> Any:
    return json.loads((EXAMPLES / kind / "a.json").read_text())


_AGENT_TOOL = {
    "type": "mcp_server",
    "name": "projects/my-proj/locations/global/mcpServers/s1",
}


@pytest.mark.parametrize("id_key", ["project_id", "projectId"])
def test_an_agents_mcp_reference_is_rewritten_onto_the_listed_project_form(
    id_key: str,
) -> None:
    """The listing asks by project number, so a tool naming the same project by id
    would point at a placeholder. Both spellings of the id have to be read: the project
    sweep is cached for the whole run and parsed with whichever case style the kind that
    filled it asked for, so a camelCase sweep must not silently skip the rewrite."""
    agent = {
        "__project": {"name": "projects/000000000000", id_key: "my-proj"},
        "tools": [_AGENT_TOOL],
    }
    assert _apply(_relation("gcpAgent", "mcpServers"), agent) == [
        "projects/000000000000/locations/global/mcpServers/s1"
    ]


def test_an_mcp_reference_to_another_project_is_left_alone() -> None:
    """Another project's number is not knowable from this payload, so rewriting it
    would point the relation at a server that does not exist."""
    agent = {
        "__project": {"name": "projects/000000000000", "project_id": "my-proj"},
        "tools": [
            {
                "type": "mcp_server",
                "name": "projects/other-proj/locations/global/mcpServers/s1",
            }
        ],
    }
    assert _apply(_relation("gcpAgent", "mcpServers"), agent) == [
        "projects/other-proj/locations/global/mcpServers/s1"
    ]


def _identifier(kind: str) -> str:
    return str(_mappings()[kind]["port"]["entity"]["mappings"]["identifier"])


def test_the_agent_mcp_relation_resolves_against_the_shipped_mcp_example() -> None:
    """The relation has to produce the identifier the gcpMcpServer mapping produces,
    not merely something that looks like it, or the shipped defaults relate an agent
    to a placeholder."""
    target = _apply(_relation("gcpAgent", "mcpServers"), _example("gcpAgent"))
    identifier = _apply(_identifier("gcpMcpServer"), _example("gcpMcpServer"))
    assert target == [identifier]


@pytest.mark.parametrize(
    "kind, container",
    [("gcpMcpServer", "interfaces"), ("gcpRegistryAgent", "protocols")],
)
def test_a_credential_in_an_interface_url_never_reaches_the_catalogue(
    kind: str, container: str
) -> None:
    """A registered server may carry userinfo in its URL. Only the origin is kept, and
    the credential has to come off it."""
    url = {"url": "https://user:pass@host.example.com/mcp"}
    payload: Any = (
        {container: [url]}
        if container == "interfaces"
        else {container: [{"interfaces": [url]}]}
    )
    assert _apply(_property(kind, "interfaceOrigins"), payload) == [
        "https://host.example.com"
    ]


@pytest.mark.parametrize(
    "publisher, ingested",
    [
        ("projects/p/locations/global/publishers/cloud.google.com", False),
        (
            "projects/p/locations/global/publishers/discoveryengine.googleapis.com",
            False,
        ),
        ("projects/p/locations/global/publishers/acme-corp", True),
        ("", True),
    ],
)
def test_the_skill_selector_keeps_only_what_the_customer_published(
    publisher: str, ingested: bool
) -> None:
    """Every skill in the probe project was Google's, so an unfiltered install would
    hand a customer hundreds of entities they did not create."""
    query = str(_mappings()["gcpAgentSkill"]["selector"]["query"])
    assert _apply(query, {"publisher": publisher} if publisher else {}) is ingested
