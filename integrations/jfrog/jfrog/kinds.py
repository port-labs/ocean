from enum import StrEnum


class ObjectKind(StrEnum):
    PROJECT = "project"
    REPOSITORY = "repository"
    BUILD = "build"
    DOCKER_TAG = "docker-tag"
    ARTIFACT = "artifact"
    VULNERABILITY = "vulnerability"
