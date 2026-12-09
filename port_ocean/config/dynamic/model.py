"""The settings model, in both directions.

Spec to model for an integration that declares none, model to spec for one that
does. Both sit on ``DynamicIntegrationConfig`` so the coercion rule is written
once.
"""

import json
from typing import Any, Type

from humps import decamelize
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    create_model,
    field_validator,
)
from pydantic.fields import FieldInfo

from port_ocean.config.base import BaseOceanModel, sensitive_field
from port_ocean.config.dynamic.registry import (
    PASS_THROUGH_KEYS,
    SPEC_KEY_ORDER,
    SPEC_TYPES,
    field_shape,
    spec_type_of,
)
from port_ocean.config.dynamic.spec import Configuration, SettingDependency


class DynamicIntegrationConfig(BaseOceanModel):
    """Spec-driven integration config that also keeps undeclared keys.

    Fields from ``.port/spec.json`` are typed and validated. Extra keys (for
    example env-only overrides not exposed in the spec) are preserved so
    integrations can read them from ``ocean.integration_config`` rather than
    reading straight from the env.
    """

    model_config = ConfigDict(extra="allow")

    @field_validator("*", mode="before")
    @classmethod
    def _dynamic_parse(cls, value: Any, info: Any) -> Any:
        """One copy of the rule, inherited by both models built on this base.

        The spec-derived model and a declared IntegrationConfigModel coerce
        values identically, so neither carries its own.
        """
        return dynamic_parse(value, cls.model_fields[info.field_name])


def dynamic_parse(value: Any, field: FieldInfo) -> Any:
    base, _ = field_shape(field)
    should_json_load = isinstance(base, type) and issubclass(base, (dict, list))
    if isinstance(value, str) and should_json_load:
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            pass
    return value


def default_config_factory(configurations: Any) -> Type[BaseModel]:
    configurations = TypeAdapter(list[Configuration]).validate_python(configurations)
    fields: dict[str, tuple[Any, Any]] = {}

    for config in configurations:
        if config.type not in SPEC_TYPES:
            raise ValueError(f"Unknown type: {config.type}")
        field_type: Any = SPEC_TYPES[config.type].python

        default: Any = ... if config.required else None
        if config.default is not None:
            default = TypeAdapter(field_type).validate_python(config.default)
        fields[decamelize(config.name)] = (
            field_type,
            sensitive_field(default=default) if config.sensitive else Field(default),
        )

    dynamic_model = create_model(  # type: ignore
        "Config",
        __base__=DynamicIntegrationConfig,
        **fields,
    )
    return dynamic_model


def config_field(
    *,
    name: str,
    required: bool,
    description: str,
    title: str | None = None,
    sensitive: bool | None = None,
    enum: list[str] | None = None,
    format: str | None = None,
    example: Any = None,
    items: dict[str, Any] | None = None,
    dependencies: list[SettingDependency] | None = None,
    runtimes: list[str] | None = None,
    **kwargs: Any,
) -> Any:
    """Declare a setting that ``.port/spec.json`` publishes.

    ``runtimes`` declares which runtimes publish the setting, replacing the
    regex list Port matches names against. Nothing in Ocean reads it and its
    shape is Port's to decide, so it is published verbatim and typed ``Any``:
    whichever shape Port settles on needs no change here.

    ``name`` and ``required`` are declared rather than derived from the field,
    because neither derivation is total: camelize does not reproduce every
    published name (10 of the 263 committed settings), and a spec setting may be
    required while carrying a default (7 of them), which Pydantic cannot express.

    The spec ``type`` is NOT declared. It is derived from the annotation by
    ``spec_type_of``, so a field can never publish a type it does not enforce --
    a ``str`` cannot be published as ``url`` while skipping normalisation.
    """
    if "type" in kwargs:
        raise TypeError(
            f"config_field(name={name!r}) was given type={kwargs['type']!r}. The spec "
            "type is derived from the annotation, so declaring it could publish a type "
            "the field does not enforce. Change the annotation instead."
        )

    extra: dict[str, Any] = dict(kwargs.pop("json_schema_extra", None) or {})
    extra["name"] = name
    extra["required"] = required
    if sensitive is not None:
        # None means "not declared"; False is declared and 29 committed settings
        # write it, so it has to survive a round trip.
        extra["sensitive"] = sensitive
    for key, value in (
        ("enum", enum),
        ("format", format),
        ("example", example),
        ("items", items),
        ("runtimes", runtimes),
    ):
        if value is not None:
            extra[key] = value
    if dependencies is not None:
        extra["dependencies"] = [
            dependency.model_dump(by_alias=True, exclude_none=True)
            for dependency in dependencies
        ]
    return Field(
        **kwargs,
        description=description,
        title=title,
        json_schema_extra=extra,
    )


class IntegrationConfigModel(DynamicIntegrationConfig):
    """Base class for an integration's typed settings model.

    Field declaration order is the install form's field order, because
    ``configurations`` is iterated in array order to build the form.
    """

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        for field_name, field in cls.model_fields.items():
            where = f"Field '{field_name}' in '{cls.__name__}'"
            extra = field.json_schema_extra
            if not isinstance(extra, dict) or "name" not in extra:
                raise TypeError(f"{where} must be declared with config_field()")

            published_name = str(extra["name"])
            if field_name != decamelize(published_name):
                raise TypeError(
                    f"{where} declares name={published_name!r}, which arrives as "
                    f"{decamelize(published_name)!r}. Values are matched to fields by "
                    "the decamelized published name, so this field would read nothing."
                )

            if not extra["required"] and field.is_required():
                raise TypeError(
                    f"{where} declares required=False but has no default, so the "
                    "spec would publish it as optional while the model demands it."
                )
            if (
                extra["required"]
                and not field.is_required()
                and field.get_default(call_default_factory=True) is None
            ):
                raise TypeError(
                    f"{where} declares required=True but defaults to None, so the "
                    "spec would publish it as required while the model accepts it "
                    "missing. Drop the default, or give it a real one."
                )


def spec_entry(field: FieldInfo) -> dict[str, Any]:
    """One ``configurations`` entry from one model field.

    Declared keys are read back off ``json_schema_extra``; ``description``,
    ``title`` and ``default`` are the only values derived from the field, and
    each derivation is total. ``default`` is omitted when ``None``, which no
    committed spec writes. ``sensitive`` is omitted when false, which 29 of the
    263 committed settings do write, so they lose the key on regeneration.
    """
    extra = field.json_schema_extra
    assert isinstance(extra, dict)  # IntegrationConfigModel rejects a field without it

    entry: dict[str, Any] = {
        "name": extra["name"],
        "type": spec_type_of(field),
        "required": extra["required"],
        "description": field.description,
    }
    if field.title is not None:
        entry["title"] = field.title
    if not field.is_required():
        default = field.get_default(call_default_factory=True)
        if default is not None:
            entry["default"] = default
    for key in PASS_THROUGH_KEYS:
        if key in extra:
            entry[key] = extra[key]

    return {key: entry[key] for key in SPEC_KEY_ORDER if key in entry}


def generate_configurations(
    model: Type[IntegrationConfigModel],
) -> list[dict[str, Any]]:
    """The ``configurations`` array of ``.port/spec.json`` from *model*."""
    return [spec_entry(field) for field in model.model_fields.values()]
