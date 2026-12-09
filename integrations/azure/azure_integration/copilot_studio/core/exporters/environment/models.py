from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def normalize_url(url: str | None) -> str | None:
    return url.strip().rstrip("/").lower() if url else None


class DataverseOrganization(BaseModel):
    """`Detail` of a Dataverse RetrieveCurrentOrganization response.

    Unknown fields are kept so JQ mappings can still reach them.
    """

    model_config = ConfigDict(extra="allow")

    EnvironmentId: str | None = None
    OrganizationId: str | None = None
    FriendlyName: str | None = None
    UniqueName: str | None = None
    Geo: str | None = None

    def to_environment(self, environment_url: str) -> dict[str, Any]:
        """Common environment shape for JQ; the raw vendor fields are kept."""
        return {
            **self.model_dump(exclude_unset=True),
            "id": self.EnvironmentId or self.OrganizationId,
            "displayName": self.FriendlyName or self.UniqueName,
            "type": None,
            "region": self.Geo,
            "url": normalize_url(environment_url),
        }


class RetrieveCurrentOrganizationResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    Detail: DataverseOrganization = Field(default_factory=DataverseOrganization)
