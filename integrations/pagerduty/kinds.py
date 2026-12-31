from enum import StrEnum


class Kinds(StrEnum):
    SERVICES = "services"
    INCIDENTS = "incidents"
    SCHEDULES = "schedules"
    SCHEDULES_V3 = "schedules_v3"
    ONCALLS = "oncalls"
    ESCALATION_POLICIES = "escalation_policies"
