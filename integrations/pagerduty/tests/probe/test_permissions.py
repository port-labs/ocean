import json
from pathlib import Path

from port_ocean.core.probe import ProbeCheckStatus

from probe.permissions import (
    PERMISSION_SUFFIX,
    PagerDutyKindPermissionVerdict,
    endpoint_for,
)

SPEC_PATH = Path(__file__).parents[2] / ".port" / "spec.json"


def test_spec_kinds_and_declared_permissions_match() -> None:
    """The probe checks the kinds the spec offers, and a kind declares its
    permission on its resource config, so a kind added to one but not the other
    would go unchecked or be probed with no mapping."""
    spec = json.loads(SPEC_PATH.read_text())
    spec_kinds = {
        resource["kind"]
        for feature in spec["features"]
        for resource in feature["resources"]
    }

    assert spec_kinds == set(PagerDutyKindPermissionVerdict().kind_permissions)


KIND_ENDPOINTS = {"schedules_v3": "schedules"}


def test_every_kind_declares_a_checkable_permission() -> None:
    kind_permissions = PagerDutyKindPermissionVerdict().kind_permissions

    assert set(kind_permissions) == {
        "services",
        "incidents",
        "schedules",
        "schedules_v3",
        "oncalls",
        "escalation_policies",
    }
    for kind, permissions in kind_permissions.items():
        for permission in permissions:
            assert permission.endswith(PERMISSION_SUFFIX)
            # the exporter reads the endpoint named after the kind. Shift-based
            # schedules live at /v3/schedules, which the classic schedules.read
            # check stands in for.
            assert endpoint_for(permission) == KIND_ENDPOINTS.get(kind, kind)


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
