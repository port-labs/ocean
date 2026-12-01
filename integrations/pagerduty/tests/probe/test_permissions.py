from probe.permissions import PERMISSION_ENDPOINTS, PagerDutyKindPermissionVerdict
from port_ocean.core.probe import ProbeCheckStatus


def test_every_kind_declares_a_checkable_permission() -> None:
    kind_permissions = PagerDutyKindPermissionVerdict().kind_permissions

    assert set(kind_permissions) == {
        "services",
        "incidents",
        "schedules",
        "oncalls",
        "escalation_policies",
    }
    for permissions in kind_permissions.values():
        assert all(permission in PERMISSION_ENDPOINTS for permission in permissions)


def test_verdict_messages_name_the_endpoint_and_scope() -> None:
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
