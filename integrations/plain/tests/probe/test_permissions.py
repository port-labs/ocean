from integration import PlainPortAppConfig
from plain.probe.permissions import (
    PlainKindPermissionVerdict,
    authentication_failure_message,
)
from port_ocean.core.handlers.port_app_config.validators import (
    get_kind_probe_permissions,
)
from port_ocean.core.probe import ProbeCheckStatus


def test_plain_kind_permission_verdict_loads_kind_probe_permissions() -> None:
    verdict = PlainKindPermissionVerdict()

    assert verdict.kind_permissions == get_kind_probe_permissions(PlainPortAppConfig)
    assert verdict.kind_permissions["machine-user"] == ("machineUser:read",)
    assert verdict.kind_permissions["user"] == ("user:read", "roles:read")
    assert verdict.kind_permissions["thread-message"] == (
        "thread:read",
        "timeline:read",
    )
    assert verdict.kind_permissions["discussion"] == (
        "thread:read",
        "threadDiscussion:read",
    )
    assert verdict.kind_permissions["discussion-message"] == (
        "thread:read",
        "threadDiscussion:read",
        "threadDiscussionMessage:read",
    )


def test_account_related_kinds_require_the_account_permissions() -> None:
    kind_permissions = PlainKindPermissionVerdict().kind_permissions

    assert kind_permissions["account"] == (
        "account:read",
        "accountField:read",
        "tier:read",
    )
    assert kind_permissions["customer"] == (
        "customer:read",
        "customerAccountMembership:read",
        "account:read",
    )
    assert kind_permissions["thread"] == ("thread:read", "tier:read", "account:read")


def test_no_kind_still_requires_a_tenant_permission() -> None:
    kind_permissions = PlainKindPermissionVerdict().kind_permissions

    assert "tenant" not in kind_permissions
    for permissions in kind_permissions.values():
        assert not any("enant" in permission for permission in permissions)


def test_the_account_kind_reports_each_missing_account_permission() -> None:
    verdict = PlainKindPermissionVerdict()

    status, message = verdict.verdict("account", {"account:read": True})
    assert status is ProbeCheckStatus.FAILURE
    assert message == "Missing permission(s): accountField:read, tier:read"

    status, message = verdict.verdict(
        "customer", {"customer:read": True, "customerTenantMembership:read": True}
    )
    assert status is ProbeCheckStatus.FAILURE
    assert message == (
        "Missing permission(s): customerAccountMembership:read, account:read"
    )

    status, message = verdict.verdict(
        "thread", {"thread:read": True, "tier:read": True}
    )
    assert status is ProbeCheckStatus.FAILURE
    assert message == "Missing permission(s): account:read"

    full = {
        "account:read": True,
        "accountField:read": True,
        "tier:read": True,
        "customer:read": True,
        "customerAccountMembership:read": True,
        "thread:read": True,
    }
    for kind in ("account", "customer", "thread"):
        status, _ = verdict.verdict(kind, full)
        assert status is ProbeCheckStatus.SUCCESS


def test_plain_kind_permission_verdict_success_and_failure() -> None:
    verdict = PlainKindPermissionVerdict()

    status, message = verdict.verdict(
        "machine-user",
        {"machineUser:read": True},
    )
    assert status is ProbeCheckStatus.SUCCESS
    assert "machineUser:read" in message

    status, message = verdict.verdict(
        "user",
        {"user:read": True},
    )
    assert status is ProbeCheckStatus.FAILURE
    assert message == "Missing permission(s): roles:read"


def test_authentication_failure_message_for_401() -> None:
    assert authentication_failure_message(status_code=401) == (
        "Failed to verify Plain authentication. "
        "Ensure the API URL and API token are valid."
    )


def test_authentication_failure_message_for_404() -> None:
    assert authentication_failure_message(status_code=404) == (
        "Could not find the Plain GraphQL endpoint at the configured URL, "
        "please ensure the API URL is correct."
    )


def test_authentication_failure_message_for_other_status() -> None:
    assert authentication_failure_message(status_code=500) == (
        "Could not verify the connection to Plain. "
        "Ensure the API URL is correct and that Plain is reachable."
    )
