from enum import StrEnum


class ObjectKind(StrEnum):
    """Every Copilot Studio kind the Azure integration syncs. Kinds are added one PR at a time.

    Each kind also goes in ResourceKindsWithSpecialHandling (azure_integration/utils.py)
    so the generic ARM resync skips it.
    """
