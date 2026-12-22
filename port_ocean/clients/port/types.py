from enum import Enum
from typing import TypedDict


class UserAgentType(Enum):
    exporter = "exporter"
    gitops = "gitops"


class KafkaCreds(TypedDict):
    username: str
    password: str


class RequestOptions(TypedDict):
    merge: bool
    create_missing_related_entities: bool
    delete_dependent_entities: bool
    validation_only: bool
