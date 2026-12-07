"""What a spec type and a spec key are, and how a field is read for them.

``SPEC_KEYS`` is the single description of a ``configurations`` key. The
published key order, the keys copied off a field's declaration and the kwargs
the scaffold renders are all derived from it, so adding a key is one edit.
"""

from types import UnionType
from typing import Annotated, Any, NamedTuple, Union, get_args, get_origin

from pydantic import AnyUrl, BeforeValidator, TypeAdapter
from pydantic.fields import FieldInfo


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


class SpecKey(NamedTuple):
    """One key of a ``configurations`` entry, and how each consumer treats it.

    Three consumers ask three different things of a key: where the published
    array puts it, whether it is read off the field's declaration, and whether
    the scaffold renders it as a ``config_field`` keyword. Answered once per
    key here, so none of the three can disagree about a key the others know.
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

SPEC_KEY_ORDER = tuple(key.name for key in SPEC_KEYS)

PASS_THROUGH_KEYS = tuple(
    key.name for key in SPEC_KEYS if key.declared and key.optional
)
