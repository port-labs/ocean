import json
from types import UnionType
from typing import (
    Annotated,
    Any,
    NamedTuple,
    Optional,
    Type,
    Union,
    get_args,
    get_origin,
)

from humps import decamelize
from pydantic import (
    AnyUrl,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    create_model,
    field_validator,
    model_validator,
)
from pydantic.fields import FieldInfo

from port_ocean.config.base import BaseOceanModel, sensitive_field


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


def _normalize_no_trailing_slash_url(value: Any) -> Any:
    if value is None:
        return value

    if isinstance(value, (bytes, bytearray)):
        try:
            value = value.decode()
        except UnicodeDecodeError as exc:
            raise ValueError("URL bytes must be valid UTF-8") from exc
    else:
        value = str(value)

    if value != "/":
        value = value.rstrip("/")
    TypeAdapter(AnyUrl).validate_python(value)
    return value


NoTrailingSlashUrl = Annotated[str, BeforeValidator(_normalize_no_trailing_slash_url)]


class SpecType(NamedTuple):
    """The two halves of a spec type, so they cannot drift apart."""

    python: Any  # what a field carrying this spec type must be annotated with
    source: str  # what `ocean integration-config init` renders into the model


SPEC_TYPES: dict[str, SpecType] = {
    "string": SpecType(str, "str"),
    "url": SpecType(NoTrailingSlashUrl, "NoTrailingSlashUrl"),
    "integer": SpecType(int, "int"),
    "boolean": SpecType(bool, "bool"),
    "object": SpecType(dict, "dict[str, Any]"),
    "array": SpecType(list, "list[Any]"),
}


class Configuration(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    type: str
    required: bool = False
    default: Optional[Any] = None
    sensitive: bool = False


def unwrap_optional(annotation: Any) -> Any:
    if get_origin(annotation) in (Union, UnionType):
        arms = [arm for arm in get_args(annotation) if arm is not type(None)]
        if len(arms) == 1:
            return arms[0]
    return annotation


def _split_annotated(annotation: Any) -> tuple[Any, tuple[Any, ...]]:
    if get_origin(annotation) is Annotated:
        base, *metadata = get_args(annotation)
        return base, tuple(metadata)
    return annotation, ()


def field_shape(field: FieldInfo) -> tuple[Any, tuple[Any, ...]]:
    """The field's base type and every piece of annotation metadata on it.

    Pydantic moves ``Annotated`` metadata off a bare field into ``field.metadata``
    and leaves it inside the annotation when the field is optional, so both
    places have to be read. Generic parameters are dropped: ``list[str]`` and
    ``list`` are one spec type.
    """
    base, inline = _split_annotated(unwrap_optional(field.annotation))
    return get_origin(base) or base, (*field.metadata, *inline)


def spec_type_of(field: FieldInfo) -> str:
    """The spec type the field enforces.

    Matches the registry by base type plus metadata containment rather than
    annotation equality, so a field carrying its own constraints
    (``min_length``, ``ge``, ``pattern``) still resolves. ``url`` outranks
    ``string`` because its registry entry carries a validator the field must
    also have.
    """
    base, metadata = field_shape(field)
    best: tuple[int, str] | None = None
    for spec_type, registry in SPEC_TYPES.items():
        registry_base, registry_metadata = _split_annotated(registry.python)
        registry_base = get_origin(registry_base) or registry_base
        if base is not registry_base:
            continue
        if not all(item in metadata for item in registry_metadata):
            continue
        if best is None or len(registry_metadata) > best[0]:
            best = (len(registry_metadata), spec_type)

    if best is None:
        raise TypeError(
            f"no spec type enforces {base!r}. Use one of the types in SPEC_TYPES "
            f"({', '.join(sorted(SPEC_TYPES))}), or add it to SPEC_TYPES and to the "
            "derivation grid's SAMPLES and ANNOTATIONS together."
        )
    return best[1]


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


class DependencyWhen(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    equals: str | None = None
    in_: list[str] | None = Field(default=None, alias="in")

    @model_validator(mode="after")
    def _exactly_one_operator(self) -> "DependencyWhen":
        """One rule for every consumer of a dependency.

        Port drives conditional-required from this, and a ``when`` with neither
        operator matches nothing, so the setting it governs would never become
        required. The scaffold reads one or the other directly.
        """
        if (self.equals is None) == (self.in_ is None):
            raise ValueError(
                "a dependency's when needs exactly one of equals or in, "
                f"got equals={self.equals!r} and in={self.in_!r}"
            )
        return self


class DependencyThen(BaseModel):
    required: bool


class SettingDependency(BaseModel):
    on: str
    when: DependencyWhen
    then: DependencyThen


class SpecKey(NamedTuple):
    """One key of a ``configurations`` entry, and how each consumer treats it.

    Three questions used to be answered by three separate literals, which is
    how ``runtimes`` came to be added to two of them and missed by the third.
    They are all answered here, once per key, and the tuples below are derived.
    """

    name: str
    declared: bool  # read off json_schema_extra rather than derived from the field
    optional: bool  # left out of the entry when there is no value for it
    kwarg: bool  # `ocean integration-config init` renders it as a config_field kwarg


SPEC_KEYS: tuple[SpecKey, ...] = (
    SpecKey("name", declared=True, optional=False, kwarg=False),
    SpecKey("title", declared=False, optional=True, kwarg=True),
    SpecKey("description", declared=False, optional=False, kwarg=False),
    SpecKey("type", declared=False, optional=False, kwarg=False),
    SpecKey("items", declared=True, optional=True, kwarg=True),
    SpecKey("enum", declared=True, optional=True, kwarg=True),
    SpecKey("format", declared=True, optional=True, kwarg=True),
    SpecKey("example", declared=True, optional=True, kwarg=True),
    SpecKey("required", declared=True, optional=False, kwarg=False),
    SpecKey("default", declared=False, optional=True, kwarg=False),
    SpecKey("sensitive", declared=True, optional=True, kwarg=False),
    SpecKey("dependencies", declared=True, optional=True, kwarg=False),
    SpecKey("runtimes", declared=True, optional=True, kwarg=True),
)

# Tuple order is the order the published array uses, which is the install
# form's field order.
SPEC_KEY_ORDER = tuple(key.name for key in SPEC_KEYS)

# Declared on the field and copied through only when present. `name` and
# `required` are declared but never absent; the rest are derived from the field.
PASS_THROUGH_KEYS = tuple(
    key.name for key in SPEC_KEYS if key.declared and key.optional
)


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
