"""Pydantic models of the ``factory_executor.json`` integration definition.

``FactoryExecutor`` is the contract an integration publishes so the software
factory can run an executor of that kind without a hand-written adapter. The
static fields mirror the factory's ``ExecutorAdapter``; the functions of the
adapter are described declaratively under ``behavior`` for the factory to
interpret.

``kind`` is the factory's executor id (for example ``claude_managed_agent``),
not the integration's package or image name.
"""

from typing import Annotated, Any, Literal

from pydantic.v1 import BaseModel, Extra, Field

AnswerMode = Literal["structured", "plain", "ignored"]


class _ContractModel(BaseModel):
    class Config:
        allow_population_by_field_name = True
        extra = Extra.forbid


class WorkflowRoute(_ContractModel):
    outlet: str = Field(
        title="Outlet",
        description="The route of the system workflow that runs this executor.",
    )
    title: str = Field(title="Title", description="Display name of the route.")


class IntegrationRelation(_ContractModel):
    source: str = Field(
        title="Source", description="Factory blueprint the relation starts from."
    )
    name: str = Field(title="Name", description="Relation identifier.")
    target: str = Field(
        title="Target",
        description="Blueprint of the integration the relation points to.",
    )
    title: str = Field(title="Title", description="Relation title.")
    integration: str = Field(
        title="Integration",
        description="Display name of the integration that owns the target blueprint.",
    )


# --- validation rules (tagged union on ``type``) ---------------------------


class ExecutionIdentityServiceAccountRule(_ContractModel):
    type: Literal["execution_identity_service_account"] = Field(
        title="Type",
        description="The execution identity of the stage must be an org service account.",
    )
    settings_path: str = Field(
        default="executor_settings.execution_identity",
        alias="settingsPath",
        title="Settings path",
        description="Path in the stage that holds the execution identity.",
    )


class InstallationResolveRule(_ContractModel):
    type: Literal["installation_resolve"] = Field(
        title="Type",
        description="The stage runs on one of the org's installations of the integration.",
    )
    gateway: str = Field(
        title="Gateway",
        description="Installation lookup the factory uses, for example claude, azure or cursor.",
    )
    settings_field: str = Field(
        default="installation_id",
        alias="settingsField",
        title="Settings field",
        description="Field of the executor settings that names the installation.",
    )
    integration_title: str = Field(
        alias="integrationTitle",
        title="Integration title",
        description="Display name of the integration in validation messages.",
    )


class WorkflowCustomExecutorRule(_ContractModel):
    type: Literal["workflow_custom_executor"] = Field(
        title="Type",
        description="The workflow named by the stage must exist and fit the executor.",
    )
    workflow_setting: str = Field(
        default="workflow",
        alias="workflowSetting",
        title="Workflow setting",
        description="Field of the executor settings that names the workflow.",
    )
    required_inputs: list[str] = Field(
        default_factory=list,
        alias="requiredInputs",
        title="Required inputs",
        description="Inputs the workflow's self-service trigger must declare.",
    )
    subworkflow_trigger_id: str | None = Field(
        default=None,
        alias="subworkflowTriggerId",
        title="Sub-workflow trigger id",
        description="Published trigger node a sub-workflow must have, when the stage runs it as one.",
    )


ValidationRule = Annotated[
    ExecutionIdentityServiceAccountRule
    | InstallationResolveRule
    | WorkflowCustomExecutorRule,
    Field(discriminator="type"),
]


# --- behavior ---------------------------------------------------------------


class ContinueSessionSpec(_ContractModel):
    session_properties: list[str] = Field(
        alias="sessionProperties",
        title="Session properties",
        description="Properties of the previous try, in order, that hold the session to continue.",
    )
    continue_outcomes: list[str] = Field(
        default_factory=lambda: ["failed", "needs_info"],
        alias="continueOutcomes",
        title="Continue outcomes",
        description="Outcomes of the previous try after which its session is continued.",
    )
    equal_settings: list[str] = Field(
        default_factory=list,
        alias="equalSettings",
        title="Equal settings",
        description="Executor settings that must be equal in the previous and the next try.",
    )
    same_execution_identity: bool = Field(
        default=True,
        alias="sameExecutionIdentity",
        title="Same execution identity",
        description="Whether the previous try must have run as the same identity.",
    )


class RecordReportSpec(_ContractModel):
    when_input: str = Field(
        alias="whenInput",
        title="When input",
        description="Report input key that must be present for this rule to apply.",
    )
    properties: dict[str, str] = Field(
        default_factory=dict,
        title="Properties",
        description="Try property to JQ expression over {input, run}.",
    )
    relations: dict[str, str] = Field(
        default_factory=dict,
        title="Relations",
        description="Try relation to JQ expression over {input, run}.",
    )


class BeforeStopSpec(_ContractModel):
    node: str = Field(
        title="Node", description="System workflow node whose output holds the session."
    )
    required_outputs: list[str] = Field(
        default_factory=list,
        alias="requiredOutputs",
        title="Required outputs",
        description="Output keys of the node that must be non-empty strings.",
    )
    relations: dict[str, str] = Field(
        default_factory=dict,
        title="Relations",
        description="Try relation to JQ expression over the node outputs.",
    )
    skip_when_property_set: str | None = Field(
        default=None,
        alias="skipWhenPropertySet",
        title="Skip when property set",
        description="Property of the try that, when already set, makes this rule a no-op.",
    )
    keep_run_when_recorded: bool = Field(
        default=True,
        alias="keepRunWhenRecorded",
        title="Keep run when recorded",
        description="Whether the workflow run is left to end by itself once the session is recorded.",
    )


class FactoryExecutorBehavior(_ContractModel):
    stage_relations: dict[str, str] = Field(
        default_factory=dict,
        alias="stageRelations",
        title="Stage relations",
        description="Stage relation name to JQ expression over the stage.",
    )
    report_instructions: list[str] = Field(
        default_factory=list,
        alias="reportInstructions",
        title="Report instructions",
        description="Lines that tell the executor how to report back.",
    )
    continue_session: ContinueSessionSpec | None = Field(
        default=None,
        alias="continueSession",
        title="Continue session",
        description="How the next try continues the session of the previous one.",
    )
    validate_rules: list[ValidationRule] = Field(
        default_factory=list,
        alias="validate",
        title="Validate",
        description="Rules that the stage settings must satisfy.",
    )
    record_report: list[RecordReportSpec] = Field(
        default_factory=list,
        alias="recordReport",
        title="Record report",
        description="What a report says about the executor's run, to record on the try.",
    )
    before_stop: BeforeStopSpec | None = Field(
        default=None,
        alias="beforeStop",
        title="Before stop",
        description="What to record when the try's workflow run is about to stop.",
    )


class FactoryExecutor(_ContractModel):
    kind: str = Field(
        title="Kind",
        description="The factory's executor id, for example claude_managed_agent. Not the integration's package or image name.",
    )
    route: WorkflowRoute | None = Field(
        default=None,
        title="Route",
        description="The route of the system workflow that runs this executor, or null.",
    )
    answer: AnswerMode = Field(
        title="Answer",
        description="How the executor's final answer is read.",
    )
    ended_without_report: str | None = Field(
        default=None,
        alias="endedWithoutReport",
        title="Ended without report",
        description="Why a try fails when the executor ends without reporting, or null when that is a success.",
    )
    ends_with_its_run: bool = Field(
        default=False,
        alias="endsWithItsRun",
        title="Ends with its run",
        description="Whether the executor's work lasts as long as the system workflow's run.",
    )
    records_its_run: bool = Field(
        default=False,
        alias="recordsItsRun",
        title="Records its run",
        description="Whether the system workflow's run records itself on the try as its first step.",
    )
    worked_by_person: bool = Field(
        default=False,
        alias="workedByPerson",
        title="Worked by person",
        description="Whether a person does the work, so the one who finishes the try is recorded.",
    )
    executor_nodes: list[str] | None = Field(
        default=None,
        alias="executorNodes",
        title="Executor nodes",
        description="Nodes of the system workflow's run that are this executor's own work, or null for all.",
    )
    session_url_keys: list[str] = Field(
        default_factory=list,
        alias="sessionUrlKeys",
        title="Session URL keys",
        description="Output keys that hold the link to the executor's session.",
    )
    stage_relation_names: list[str] = Field(
        default_factory=list,
        alias="stageRelationNames",
        title="Stage relation names",
        description="Stage relations that derive from this executor's settings.",
    )
    stage_relation_targets: dict[str, str] = Field(
        default_factory=dict,
        alias="stageRelationTargets",
        title="Stage relation targets",
        description="Relation name to the blueprint of the target an integration writes.",
    )
    integration_relations: list[IntegrationRelation] = Field(
        default_factory=list,
        alias="integrationRelations",
        title="Integration relations",
        description="Relations of the factory blueprints to the integration's own, added at install.",
    )
    behavior: FactoryExecutorBehavior = Field(
        default_factory=FactoryExecutorBehavior,
        title="Behavior",
        description="Declarative description of the executor's functions.",
    )

    def to_definition(self) -> dict[str, Any]:
        return self.dict(by_alias=True)
