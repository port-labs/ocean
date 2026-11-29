from __future__ import annotations

from typing import Any, ClassVar

from pydantic.v1 import BaseModel, Field, validator

from port_ocean.clients.port.types import RequestOptions

CUSTOM_KIND = "__custom__"
ProbePermissions = tuple[str, ...] | dict[str, tuple[str, ...]]


class Rule(BaseModel):
    property: str = Field(title="Property", description="The property to search on.")
    operator: str = Field(
        title="Operator", description="The operator to use for the search."
    )
    value: str = Field(title="Value", description="The value to search for.")


class IngestSearchQuery(BaseModel):
    combinator: str = Field(
        title="Combinator",
        description="The combinator to use for the search, avaliable: 'and', 'or'.",
    )
    rules: list[Rule | IngestSearchQuery] = Field(
        title="Rules", description="The rules to use for the search."
    )


class EntityMapping(BaseModel):
    identifier: str | IngestSearchQuery = Field(
        title="Identifier", description="The identifier to use for the entity."
    )
    title: str | None = Field(
        title="Title", description="The title to use for the entity."
    )
    icon: str | None = Field(
        title="Icon", description="The icon to use for the entity."
    )
    blueprint: str = Field(
        title="Blueprint", description="The blueprint to use for the entity."
    )
    team: str | IngestSearchQuery | None = Field(
        title="Team", description="The team to use for the entity."
    )
    properties: dict[str, str] = Field(
        default_factory=dict,
        title="Properties",
        description="The properties to use for the entity.",
    )
    relations: dict[str, str | IngestSearchQuery] = Field(
        default_factory=dict,
        title="Relations",
        description="The relations to use for the entity.",
    )

    @property
    def is_using_search_identifier(self) -> bool:
        return isinstance(self.identifier, dict) or isinstance(
            self.identifier, IngestSearchQuery
        )


class MappingsConfig(BaseModel):
    mappings: EntityMapping = Field(
        title="Mappings", description="The mappings to use for the entity."
    )


class PortResourceConfig(BaseModel):
    entity: MappingsConfig = Field(
        title="Entity", description="The entity to use for the resource."
    )
    items_to_parse: str | None = Field(
        alias="itemsToParse",
        title="Items to Parse",
        description="JQ expression pointing on an array value in the raw data, on which multiple entities will be parsed from.",
    )
    items_to_parse_name: str = Field(
        alias="itemsToParseName",
        default="item",
        title="Items to Parse Name",
        description="The name of the key that will be enriched with the specific item context in the raw data.",
    )
    items_to_parse_top_level_transform: bool = Field(
        alias="itemsToParseTopLevelTransform",
        default=True,
        title="Items to Parse Top Level Transform",
        description="Whether to removes the target array specified in itemsToParse from the result data.",
    )


class Selector(BaseModel):
    query: str = Field(
        title="Query",
        description="JQ expression that will filter which objects of the specified kind will be ingested into Port.",
    )
    export_env_variables: list[str] = Field(
        alias="exportEnvVariables",
        default_factory=list,
        title="Export Env Variables",
        description="Environment variable names whose values should be included in lakehouse ingest payloads for DSP processing.",
    )


class ResourceConfig(BaseModel):
    probe_permissions: ClassVar[ProbePermissions | None] = None
    probe_description: ClassVar[str | None] = None

    kind: str = Field(
        title="Kind",
        description="key is a specifier for the object you wish to map from the tool's API.",
    )
    resource_id: str | None = Field(
        alias="resourceId",
        default=None,
        title="Resource ID",
        description=(
            "Set by Port on the executor view when the org groups resources: blocks "
            "with the same kind and selector (ignoring query) share it. Read-only; "
            "never sent back to Port."
        ),
        extra={"ui_schema": {"hidden": True}},
    )
    system_blueprint: bool = Field(
        alias="systemBlueprint",
        default=False,
        title="System blueprint",
        description=(
            "Port-owned mapping. A resync exports this resource only when it is started "
            "with systemBlueprint true. The mapping sent to the DSP sets enableDelete "
            "false, so reconciliation leaves the blueprints it writes in place."
        ),
    )
    enable_delete: bool = Field(
        alias="enableDelete",
        default=True,
        title="Enable Delete",
        description=(
            "When true (default), reconciliation may delete stale entities for this "
            "resource. When false, upserts still run but reconciliation deletes for "
            "this resource are skipped. Omit the key to keep the default (true). "
            "YAML-only in v1 (hidden from mapping form UI)."
        ),
        extra={"ui_schema": {"hidden": True}},
    )

    @validator("enable_delete", pre=True)
    def _enable_delete_must_be_bool(cls, value: object) -> object:
        # Reject string/number/null coercion so YAML `"false"` / 0 / 1 / null fail
        # validation. Omit the key for default true (Port omitempty parity).
        if not isinstance(value, bool):
            raise ValueError(
                "enableDelete must be a boolean (true or false). "
                "Omit the key to keep the default (true)."
            )
        return value

    selector: Selector = Field(
        title="Selector",
        description="Specifies extraction flags and transformation filters reagrding the data to ingest into Port.",
    )
    port: PortResourceConfig = Field(
        title="Port",
        description="Defines the mapping from the raw data to the entity and relations.",
    )


class PortAppConfig(BaseModel):
    allow_custom_kinds: ClassVar[bool] = False

    enable_merge_entity: bool = Field(
        alias="enableMergeEntity",
        default=True,
        title="Enable Merge Entity",
        description="Whether to merge entities when merging an entity.",
        extra={"ui_schema": {"hidden": True}},
    )
    delete_dependent_entities: bool = Field(
        alias="deleteDependentEntities",
        default=True,
        title="Auto-delete related entities",
        description="Automatically delete entities that have a relation to a deleted entity. Enable this to avoid orphaned relations in the catalog.",
    )
    create_missing_related_entities: bool = Field(
        alias="createMissingRelatedEntities",
        default=True,
        title="Auto-create related entities",
        description="Create related entities automatically if they don't exist in the catalog yet. Useful when ingesting entities before their dependencies.",
    )
    entity_deletion_threshold: float = Field(
        alias="entityDeletionThreshold",
        default=0.9,
        ge=0,
        le=1,
        title="Allow entity deletion",
        description="When on - deletes entities missing from the source, keeping the catalog in sync. When off - no deletions, stale entities may remain.",
    )
    resources: list[ResourceConfig] = Field(
        default_factory=list,
        title="Resources",
        description="The list of resource configurations for the integration.",
    )

    def get_port_request_options(self) -> RequestOptions:
        return {
            "delete_dependent_entities": self.delete_dependent_entities,
            "create_missing_related_entities": self.create_missing_related_entities,
            "merge": self.enable_merge_entity,
            "validation_only": False,
        }

    def to_request(self, with_resource_id: bool = False) -> dict[str, Any]:
        return {
            "deleteDependentEntities": self.delete_dependent_entities,
            "createMissingRelatedEntities": self.create_missing_related_entities,
            "enableMergeEntity": self.enable_merge_entity,
            "entityDeletionThreshold": self.entity_deletion_threshold,
            "resources": [
                resource.dict(
                    by_alias=True,
                    exclude_none=True,
                    exclude_unset=True,
                    exclude=None if with_resource_id else {"resource_id"},
                )
                for resource in self.resources
            ],
        }

    def to_dsp_lifecycle_mapping(self) -> dict[str, Any]:
        # The DSP pins this copy and groups blocks by resourceId, the same way
        # sync_raw grouped its fetches, so the ids Port served go back here.
        mapping = self.to_request(with_resource_id=True)
        for resource in mapping.get("resources", []):
            entity = resource.get("port", {}).get("entity", {})
            mappings = entity.get("mappings")
            if mappings is not None and not isinstance(mappings, list):
                entity["mappings"] = [mappings]
            # Released DSP already skips deletes for enableDelete false. The
            # systemBlueprint flag is forwarded as well, and is not required for that.
            if resource.get("systemBlueprint") is True:
                resource["enableDelete"] = False
        return mapping

    class Config:
        allow_population_by_field_name = True
        validate_assignment = True
