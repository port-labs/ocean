from port_ocean.core.probe import ProbeCheckStatus

from probe.permissions import (
    PERMISSION_SUFFIX,
    PagerDutyKindPermissionVerdict,
    endpoint_for,
)


def test_every_kind_declares_a_checkable_permission() -> None:
    kind_permissions = PagerDutyKindPermissionVerdict().kind_permissions

    assert set(kind_permissions) == {
        "services",
        "incidents",
        "schedules",
        "oncalls",
        "escalation_policies",
    }
    for kind, permissions in kind_permissions.items():
        for permission in permissions:
            assert permission.endswith(PERMISSION_SUFFIX)
            # the exporter reads the endpoint named after the kind
            assert endpoint_for(permission) == kind


def test_endpoint_is_the_permission_without_its_read_suffix() -> None:
    assert endpoint_for("escalation_policies.read") == "escalation_policies"


def test_verdict_messages_name_the_permission() -> None:
    verdict = PagerDutyKindPermissionVerdict()

    status, message = verdict.verdict("schedules", {"schedules.read": True})
    assert status is ProbeCheckStatus.SUCCESS
    assert message == "PagerDuty access verified: schedules.read"

    status, message = verdict.verdict("schedules", {"schedules.read": False})
    assert status is ProbeCheckStatus.FAILURE
    assert message == "Missing permission(s): schedules.read"


def test_unmapped_kind_is_unknown() -> None:
    status, _ = PagerDutyKindPermissionVerdict().verdict("somethingNew", {})
    assert status is ProbeCheckStatus.UNKNOWN
