from typing import Literal

from port_ocean.core.handlers.port_app_config.models import Selector
from pydantic.v1 import Field


class JFrogProjectSelector(Selector):
    enrichments: list[Literal["members"]] = Field(
        default_factory=list,
        title="Enrichments",
        description=(
            "Optional enrichments. `members` adds each project's users and groups "
            "with their roles, at two extra API calls per project."
        ),
    )


class JFrogArtifactSelector(Selector):
    modified_since_days: int = Field(
        default=30,
        alias="modifiedSinceDays",
        ge=1,
        le=3650,
        title="Modified since days",
        description="Sync files deployed or modified in the last N days. Default is 30.",
    )
    repositories: list[str] | None = Field(
        default=None,
        title="Repositories",
        description=(
            "Only sync files from these repositories. Default: every local and "
            "federated repository except Docker ones."
        ),
    )
