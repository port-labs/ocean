import json
from pathlib import Path
from typing import Any

import jq  # type: ignore[import-not-found]
import pytest
import yaml  # type: ignore[import-untyped]

from integration import (
    DiscussionMessageResourceConfig,
    DiscussionResourceConfig,
    MachineUserResourceConfig,
    PlainPortAppConfig,
    ThreadMessageResourceConfig,
    ThreadResourceConfig,
)

FIXTURES = Path("tests/fixtures")
RESOURCES = Path(".port/resources")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text())


def _apply(expression: str, data: dict[str, Any]) -> Any:
    return jq.compile(expression).input_value(data).first()


def _mappings() -> dict[str, dict[str, Any]]:
    config = yaml.safe_load((RESOURCES / "port-app-config.yml").read_text())
    return {
        resource["kind"]: resource["port"]["entity"]["mappings"]
        for resource in config["resources"]
    }


def test_blueprint_and_port_app_config_parse() -> None:
    blueprints = _load_json(RESOURCES / "blueprints.json")
    raw_config = yaml.safe_load((RESOURCES / "port-app-config.yml").read_text())
    config = PlainPortAppConfig.parse_obj(raw_config)

    assert config.create_missing_related_entities is True
    assert [resource.kind for resource in config.resources] == [
        "account",
        "user",
        "machine-user",
        "customer",
        "thread",
        "thread-message",
        "discussion",
        "discussion-message",
    ]
    identifiers = [blueprint["identifier"] for blueprint in blueprints]
    assert identifiers == [
        "plainAccount",
        "plainUser",
        "plainMachineUser",
        "plainCustomer",
        "plainThread",
        "plainThreadMessage",
        "plainDiscussion",
        "plainDiscussionMessage",
    ]
    by_id = {blueprint["identifier"]: blueprint for blueprint in blueprints}
    assert "company" not in by_id["plainCustomer"]["relations"]
    assert by_id["plainCustomer"]["relations"]["accounts"]["target"] == "plainAccount"
    assert by_id["plainCustomer"]["relations"]["accounts"]["many"] is True
    assert by_id["plainThread"]["relations"]["customer"]["target"] == "plainCustomer"
    assert by_id["plainThread"]["relations"]["account"]["target"] == "plainAccount"
    assert by_id["plainThread"]["relations"]["assignee"]["target"] == "plainUser"
    assert (
        by_id["plainThread"]["relations"]["machineAssignee"]["target"]
        == "plainMachineUser"
    )
    assert by_id["plainThread"]["schema"]["properties"]["tier"]["type"] == "string"
    assert "machineUserAssignee" not in by_id["plainThread"]["schema"]["properties"]
    assert by_id["plainMachineUser"]["schema"]["properties"]["isDeleted"]["type"] == (
        "boolean"
    )
    machine_user = next(
        resource for resource in config.resources if resource.kind == "machine-user"
    )
    assert isinstance(machine_user, MachineUserResourceConfig)
    assert machine_user.selector.exclude_deleted is False
    thread = next(
        resource for resource in config.resources if resource.kind == "thread"
    )
    assert isinstance(thread, ThreadResourceConfig)
    assert thread.selector.exclude_done_threads is False
    message = next(
        resource for resource in config.resources if resource.kind == "thread-message"
    )
    assert isinstance(message, ThreadMessageResourceConfig)
    assert message.selector.exclude_done_threads is False
    assert by_id["plainThreadMessage"]["relations"]["thread"]["target"] == "plainThread"
    discussion = next(
        resource for resource in config.resources if resource.kind == "discussion"
    )
    assert isinstance(discussion, DiscussionResourceConfig)
    assert discussion.selector.exclude_done_threads is False
    assert discussion.selector.exclude_ai_discussions is False
    discussion_message = next(
        resource
        for resource in config.resources
        if resource.kind == "discussion-message"
    )
    assert isinstance(discussion_message, DiscussionMessageResourceConfig)
    assert discussion_message.selector.exclude_done_threads is False
    assert discussion_message.selector.exclude_ai_discussions is False
    assert by_id["plainDiscussion"]["relations"]["thread"]["target"] == "plainThread"
    assert (
        "format"
        not in by_id["plainDiscussion"]["schema"]["properties"]["slackMessageLink"]
    )
    assert (
        "format"
        not in by_id["plainDiscussionMessage"]["schema"]["properties"][
            "slackMessageLink"
        ]
    )
    assert (
        by_id["plainDiscussionMessage"]["relations"]["discussion"]["target"]
        == "plainDiscussion"
    )


def test_mapping_resolves_identifiers_titles_and_relations() -> None:
    mappings = _mappings()
    account = _load_json(FIXTURES / "account.json")
    user = _load_json(FIXTURES / "user.json")
    customer = _load_json(FIXTURES / "customer.json")
    thread = _load_json(FIXTURES / "thread.json")
    machine_thread = _load_json(FIXTURES / "thread_machine_user.json")

    assert _apply(mappings["account"]["identifier"], account) == "te_1"
    assert _apply(mappings["account"]["title"], account) == "Acme EU"
    account_url = mappings["account"]["properties"]["url"]
    assert _apply(account_url, account) == "https://acme.example"
    assert _apply(account_url, {"url": "appflame.com"}) == "https://appflame.com"
    assert _apply(account_url, {"url": "http://appflame.com"}) == "http://appflame.com"
    assert _apply(account_url, {"url": None}) is None
    account_properties = mappings["account"]["properties"]
    assert _apply(account_properties["source"], account) == "HUBSPOT"
    assert _apply(account_properties["primaryDomain"], account) == "acme.example"
    assert _apply(account_properties["alternateDomains"], account) == ["acme.eu"]
    assert _apply(account_properties["isDomainAutoJoinEnabled"], account) is False
    assert _apply(account_properties["tier"], account) == "Strategic"
    assert _apply(account_properties["fields"], account) == {
        "lifecyclestage": "Customer",
        "hs_object_id": 123,
    }
    assert _apply(account_properties["tier"], {"tier": None}) is None
    assert _apply(mappings["user"]["identifier"], user) == "us_1"
    assert _apply(mappings["user"]["title"], user) == "Grace Hopper"
    assert _apply(mappings["user"]["properties"]["role"], user) == "Support"

    assert _apply(mappings["customer"]["identifier"], customer) == "c_1"
    assert _apply(mappings["customer"]["title"], customer) == "Ada Lovelace"
    assert _apply(mappings["customer"]["properties"]["email"], customer) == (
        "ada@example.com"
    )
    assert _apply(mappings["customer"]["relations"]["accounts"], customer) == [
        "te_1",
        "te_2",
    ]

    machine_user = _load_json(FIXTURES / "machine_user.json")
    assert _apply(mappings["machine-user"]["identifier"], machine_user) == "mu_1"
    assert _apply(mappings["machine-user"]["title"], machine_user) == (
        "Support Automation Bot"
    )
    assert _apply(mappings["machine-user"]["properties"]["type"], machine_user) == (
        "API_USER"
    )
    assert (
        _apply(mappings["machine-user"]["properties"]["isDeleted"], machine_user)
        is False
    )

    assert _apply(mappings["thread"]["identifier"], thread) == "th_1"
    assert _apply(mappings["thread"]["title"], thread) == "Login help"
    assert _apply(mappings["thread"]["relations"]["customer"], thread) == "c_1"
    assert _apply(mappings["thread"]["relations"]["account"], thread) == "te_1"
    assert _apply(mappings["thread"]["relations"]["assignee"], thread) == "us_1"
    assert _apply(mappings["thread"]["relations"]["machineAssignee"], thread) is None
    assert _apply(mappings["thread"]["properties"]["labels"], thread) == ["Billing"]
    assert _apply(mappings["thread"]["properties"]["tier"], thread) == "Enterprise"
    assert _apply(mappings["thread"]["properties"]["productArea"], thread) == (
        "Users, teams & permissions"
    )

    assert _apply(mappings["thread"]["title"], machine_thread) == "T-200"
    assert _apply(mappings["thread"]["relations"]["assignee"], machine_thread) is None
    assert _apply(mappings["thread"]["relations"]["account"], machine_thread) is None
    assert _apply(mappings["thread"]["properties"]["tier"], machine_thread) is None
    assert (
        _apply(mappings["thread"]["relations"]["machineAssignee"], machine_thread)
        == "mu_1"
    )
    assert _apply(mappings["thread"]["properties"]["fields"], machine_thread) == (
        "urgent=false"
    )
    assert _apply(mappings["thread"]["properties"]["productArea"], machine_thread) == (
        ""
    )


def test_thread_fields_mapping_includes_every_field_type() -> None:
    mappings = _mappings()
    thread = {
        "threadFields": [
            {
                "key": "label",
                "type": "STRING",
                "stringValue": "alpha",
                "booleanValue": None,
                "numberValue": None,
                "dateValue": None,
            },
            {
                "key": "unset_string",
                "type": "STRING",
                "stringValue": None,
                "booleanValue": None,
                "numberValue": None,
                "dateValue": None,
            },
            {
                "key": "count",
                "type": "NUMBER",
                "stringValue": None,
                "booleanValue": None,
                "numberValue": 0,
                "dateValue": None,
            },
            {
                "key": "unset_number",
                "type": "NUMBER",
                "stringValue": None,
                "booleanValue": None,
                "numberValue": None,
                "dateValue": None,
            },
            {
                "key": "flagged",
                "type": "BOOL",
                "stringValue": None,
                "booleanValue": False,
                "numberValue": None,
                "dateValue": None,
            },
            {
                "key": "enabled",
                "type": "BOOL",
                "stringValue": None,
                "booleanValue": True,
                "numberValue": None,
                "dateValue": None,
            },
            {
                "key": "unset_bool",
                "type": "BOOL",
                "stringValue": None,
                "booleanValue": None,
                "numberValue": None,
                "dateValue": None,
            },
            {
                "key": "product_area",
                "type": "ENUM",
                "stringValue": "Authentication",
                "booleanValue": None,
                "numberValue": None,
                "dateValue": None,
            },
            {
                "key": "amount",
                "type": "CURRENCY",
                "stringValue": None,
                "booleanValue": None,
                "numberValue": 12.5,
                "dateValue": None,
            },
            {
                "key": "due_at",
                "type": "DATE",
                "stringValue": None,
                "booleanValue": None,
                "numberValue": None,
                "dateValue": {"iso8601": "2026-01-03T10:00:00.000Z"},
            },
            {
                "key": "unset_date",
                "type": "DATE",
                "stringValue": None,
                "booleanValue": None,
                "numberValue": None,
                "dateValue": None,
            },
        ]
    }

    assert _apply(mappings["thread"]["properties"]["fields"], thread) == (
        "label=alpha, unset_string=null, count=0, unset_number=null, "
        "flagged=false, enabled=true, unset_bool=null, product_area=Authentication, "
        "amount=12.5, due_at=2026-01-03T10:00:00.000Z, unset_date=null"
    )


def test_mappings_handle_null_lists() -> None:
    mappings = _mappings()
    customer_no_accounts = {"accountMemberships": None}
    assert (
        _apply(mappings["customer"]["relations"]["accounts"], customer_no_accounts)
        == []
    )

    thread_no_labels = {"labels": None}
    assert _apply(mappings["thread"]["properties"]["labels"], thread_no_labels) == []

    thread_no_fields = {"threadFields": None}
    assert _apply(mappings["thread"]["properties"]["fields"], thread_no_fields) == ""
    assert (
        _apply(mappings["thread"]["properties"]["productArea"], thread_no_fields) == ""
    )


UI_STATUS_LABELS = [
    "Needs first response",
    "Needs next response",
    "Investigating",
    "Close the loop",
    "Waiting for customer",
    "Paused for later",
    "Done",
    "Ignored",
]


def _thread_status(
    status: str, detail: str | None, replied: bool = False
) -> dict[str, Any]:
    return {
        "status": status,
        "statusDetail": {"__typename": detail} if detail else None,
        "firstOutboundMessageInfo": (
            {"timestamp": {"iso8601": "2026-01-01T00:00:00Z"}} if replied else None
        ),
    }


@pytest.mark.parametrize(
    ("thread", "expected"),
    [
        (_thread_status("TODO", "ThreadStatusDetailCreated"), "Needs first response"),
        (
            _thread_status("TODO", "ThreadStatusDetailCreated", replied=True),
            "Needs first response",
        ),
        (_thread_status("TODO", "ThreadStatusDetailNewReply"), "Needs next response"),
        (_thread_status("TODO", "ThreadStatusDetailInProgress"), "Investigating"),
        (
            _thread_status("TODO", "ThreadStatusDetailThreadLinkUpdated"),
            "Close the loop",
        ),
        (
            _thread_status("TODO", "ThreadStatusDetailThreadDiscussionResolved"),
            "Close the loop",
        ),
        (_thread_status("TODO", "ThreadStatusDetailLinearUpdated"), "Close the loop"),
        (
            _thread_status("SNOOZED", "ThreadStatusDetailWaitingForCustomer"),
            "Waiting for customer",
        ),
        (
            _thread_status("SNOOZED", "ThreadStatusDetailWaitingForDuration"),
            "Paused for later",
        ),
        (
            _thread_status("SNOOZED", "ThreadStatusDetailWaitingIndefinitely"),
            "Paused for later",
        ),
        (_thread_status("SNOOZED", "ThreadStatusDetailSnoozed"), "Paused for later"),
        (_thread_status("DONE", "ThreadStatusDetailDoneManuallySet"), "Done"),
        (_thread_status("DONE", "ThreadStatusDetailDoneAutomaticallySet"), "Done"),
        (_thread_status("DONE", "ThreadStatusDetailIgnored"), "Ignored"),
        (_thread_status("TODO", None), "Needs first response"),
        (_thread_status("TODO", None, replied=True), "Needs next response"),
        (_thread_status("SNOOZED", None), "Paused for later"),
        (_thread_status("DONE", None), "Done"),
        (
            _thread_status("TODO", "ThreadStatusDetailWaitingForCustomer"),
            "Needs first response",
        ),
        (
            _thread_status(
                "TODO", "ThreadStatusDetailWaitingForCustomer", replied=True
            ),
            "Needs next response",
        ),
        (_thread_status("TODO", "ThreadStatusDetailReplied"), "Needs first response"),
        (
            _thread_status("TODO", "ThreadStatusDetailReplied", replied=True),
            "Needs next response",
        ),
        (
            _thread_status("TODO", "ThreadStatusDetailUnsnoozed"),
            "Needs first response",
        ),
        (
            _thread_status("TODO", "ThreadStatusDetailUnsnoozed", replied=True),
            "Needs next response",
        ),
        (_thread_status("TODO", "ThreadStatusDetailFuture"), "Needs first response"),
        (
            _thread_status("TODO", "ThreadStatusDetailFuture", replied=True),
            "Needs next response",
        ),
    ],
)
def test_thread_ui_status_mapping(thread: dict[str, Any], expected: str) -> None:
    expression = _mappings()["thread"]["properties"]["uiStatus"]
    assert _apply(expression, thread) == expected


def test_thread_ui_status_enum_matches_plain_ui_labels() -> None:
    blueprints = _load_json(RESOURCES / "blueprints.json")
    thread = next(bp for bp in blueprints if bp["identifier"] == "plainThread")
    properties = thread["schema"]["properties"]
    assert properties["status"]["enum"] == ["TODO", "SNOOZED", "DONE"]
    assert properties["uiStatus"]["enum"] == UI_STATUS_LABELS
    assert properties["uiStatus"]["enumColors"] == {
        "Needs first response": "red",
        "Needs next response": "orange",
        "Investigating": "blue",
        "Close the loop": "purple",
        "Waiting for customer": "yellow",
        "Paused for later": "lightGray",
        "Done": "green",
        "Ignored": "darkGray",
    }
    assert properties["statusDetail"]["type"] == "string"
    assert "enum" not in properties["statusDetail"]
    assert properties["statusChangedAt"]["format"] == "date-time"


def test_thread_status_detail_properties_from_fixtures() -> None:
    mappings = _mappings()["thread"]["properties"]
    thread = _load_json(FIXTURES / "thread.json")
    machine_thread = _load_json(FIXTURES / "thread_machine_user.json")

    assert _apply(mappings["status"], thread) == "TODO"
    assert _apply(mappings["uiStatus"], thread) == "Needs next response"
    assert _apply(mappings["statusDetail"], thread) == "ThreadStatusDetailNewReply"
    assert _apply(mappings["statusChangedAt"], thread) == "2026-01-02T00:00:00Z"
    assert _apply(mappings["uiStatus"], machine_thread) == "Ignored"
    assert _apply(mappings["statusDetail"], machine_thread) == (
        "ThreadStatusDetailIgnored"
    )


def test_thread_default_mapping_and_blueprint_carry_url_and_workspace() -> None:
    config = yaml.safe_load((RESOURCES / "port-app-config.yml").read_text())
    thread = next(r for r in config["resources"] if r["kind"] == "thread")
    properties = thread["port"]["entity"]["mappings"]["properties"]
    blueprints = _load_json(RESOURCES / "blueprints.json")
    schema = next(b for b in blueprints if b["identifier"] == "plainThread")["schema"][
        "properties"
    ]

    assert properties["url"] == ".url"
    assert properties["workspaceId"] == ".workspace.id"
    assert properties["workspaceName"] == ".workspace.name"
    assert schema["url"]["format"] == "url"
    assert {"url", "workspaceId", "workspaceName"} <= set(schema)
