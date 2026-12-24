from pydantic.v1 import BaseModel


class ProbeGroup(BaseModel):
    """A group the token is a member of, as ``GET /groups`` returns it."""

    id: int
    full_path: str
    parent_id: int | None = None
    marked_for_deletion_on: str | None = None


class ProbeNamespace(BaseModel):
    full_path: str | None = None


class ProbeProject(BaseModel):
    """A sample project. Each ``*_access_level`` says whether that feature is
    available on it: ``enabled``, ``private`` or ``disabled``."""

    id: int
    path_with_namespace: str | None = None
    namespace: ProbeNamespace | None = None
    repository_access_level: str | None = None
    releases_access_level: str | None = None
    builds_access_level: str | None = None
    environments_access_level: str | None = None

    @property
    def scope_name(self) -> str:
        """The namespace the project lives in (the user's own, or its group)."""
        return (
            (self.namespace.full_path if self.namespace else None)
            or self.path_with_namespace
            or str(self.id)
        )

    def access_level(self, feature: str) -> str | None:
        return getattr(self, f"{feature}_access_level")
