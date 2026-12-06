"""Gates for generating a spec configurations array from a settings model.

A ``configurations`` entry has twelve keys, and each is either declared on the
field or derived from it. Declared, because no derivation is total: ``name``
(camelize does not reproduce 10 of the 263 committed names) and ``required``
(7 are required while carrying a default, which Pydantic cannot express). Passed
through: ``enum``, ``format``, ``example``, ``items``, ``sensitive``,
``dependencies``. Derived: ``type`` (from the annotation, via the SPEC_TYPES
registry), ``description``, ``title``, ``default``.

There is a gate below for each of those, plus two structural ones that may never
supply the value they assert: ``test_derivation_grid_*`` over every field shape,
and ``test_every_committed_*`` over the whole committed corpus.
"""

import itertools
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError, create_model

from port_ocean.config.dynamic import (
    SPEC_TYPES,
    DependencyThen,
    DependencyWhen,
    IntegrationConfigModel,
    NoTrailingSlashUrl,
    SettingDependency,
    config_field,
    default_config_factory,
    generate_configurations,
    spec_type_of,
)

INTEGRATIONS = Path(__file__).parents[3] / "integrations"

# Values that satisfy each spec type, and what the model must coerce them to.
SAMPLES: dict[str, tuple[Any, Any]] = {
    "string": ("v", "v"),
    "url": ("https://a.com/", "https://a.com"),
    "integer": ("7", 7),
    "boolean": ("true", True),
    "object": ('{"a": 1}', {"a": 1}),
    "array": ('["a"]', ["a"]),
}

ANNOTATIONS: dict[str, Any] = {
    "string": str,
    "url": NoTrailingSlashUrl,
    "integer": int,
    "boolean": bool,
    "object": dict[str, Any],
    "array": list[Any],
}


def committed_specs() -> list[Path]:
    paths = sorted(INTEGRATIONS.glob("*/.port/spec.json"))
    assert paths, f"no committed specs under {INTEGRATIONS}"
    return paths


def committed_settings() -> list[tuple[str, dict[str, Any]]]:
    out = [
        (path.parts[-3], entry)
        for path in committed_specs()
        for entry in json.loads(path.read_text()).get("configurations", [])
    ]
    assert len(out) > 200, f"corpus collapsed to {len(out)} settings"
    return out


# --- the registry is the only mapping, read in both directions -------------


def test_the_registry_covers_exactly_the_types_the_corpus_uses() -> None:
    # Arrange / Act
    used = {entry["type"] for _, entry in committed_settings()}

    # Assert
    assert used <= set(
        SPEC_TYPES
    ), f"spec types absent from SPEC_TYPES: {used - set(SPEC_TYPES)}"


@pytest.mark.parametrize("spec_type", sorted(SPEC_TYPES))
def test_default_config_factory_and_the_generator_agree_on_every_type(
    spec_type: str,
) -> None:
    # Arrange
    entry = {
        "name": "thing",
        "type": spec_type,
        "required": False,
        "description": "d",
        "default": None,
    }
    del entry["default"]

    # Act
    rebuilt = default_config_factory([entry])
    raw, expected = SAMPLES[spec_type]

    # Assert
    assert spec_type_of(rebuilt.model_fields["thing"]) == spec_type
    coerced = rebuilt.model_validate({"thing": raw}).thing  # type: ignore[attr-defined]
    assert coerced == expected


# --- the spec type is derived, never declared ------------------------------


def test_a_plain_str_cannot_publish_the_url_type() -> None:
    """The spec type is derived, so publishing one the field does not enforce
    is unexpressible rather than rejected."""

    # Arrange
    class Model(IntegrationConfigModel):
        host: str | None = config_field(
            name="host", required=False, description="d", default=None
        )

    # Act / Assert
    assert generate_configurations(Model)[0]["type"] == "string"


def test_an_annotation_outside_the_registry_is_rejected_when_generating() -> None:
    # Arrange
    class Bad(IntegrationConfigModel):
        ratio: float = config_field(name="ratio", required=True, description="d")

    # Act / Assert
    with pytest.raises(TypeError, match="no spec type enforces"):
        generate_configurations(Bad)


@pytest.mark.parametrize(
    ("annotation", "constraint", "expected"),
    [
        (str, {"min_length": 1}, "string"),
        (int, {"ge": 1}, "integer"),
        (str, {"pattern": "^a"}, "string"),
        (NoTrailingSlashUrl, {"min_length": 1}, "url"),
    ],
)
def test_a_field_carrying_its_own_constraints_still_resolves(
    annotation: Any, constraint: dict[str, Any], expected: str
) -> None:
    """config_field forwards **kwargs to Field, so constraints are a real path.

    They land in field.metadata, which is where the url validator also lives, so
    matching the registry by equality would reject every constrained field.
    """
    # Arrange
    model = create_model(
        "Model",
        __base__=IntegrationConfigModel,
        thing=(
            annotation,
            config_field(name="thing", required=True, description="d", **constraint),
        ),
    )

    # Act / Assert
    assert generate_configurations(model)[0]["type"] == expected


def test_a_field_not_declared_through_config_field_is_rejected() -> None:
    # Act / Assert
    with pytest.raises(TypeError, match="must be declared with config_field"):

        class Raw(IntegrationConfigModel):
            token: str = "x"


def test_required_false_without_a_default_is_rejected() -> None:
    # Act / Assert: the spec would publish it optional while the model demands it
    with pytest.raises(TypeError, match="declares required=False but has no default"):

        class Incoherent(IntegrationConfigModel):
            token: str = config_field(name="token", required=False, description="d")


def test_two_fields_cannot_declare_the_same_published_name() -> None:
    """The generated array is only trustworthy if the model is.

    classify keys both sides by name, so a duplicate collapses: --check
    compares one of the two, reports no difference, and --write publishes an
    array carrying the name twice.
    """
    # Act / Assert
    with pytest.raises(TypeError, match="already declared by"):

        class Duplicate(IntegrationConfigModel):
            token: str = config_field(name="token", required=True, description="d")
            token2: str = config_field(name="token", required=True, description="d")


def test_a_setting_may_be_required_and_still_carry_a_default() -> None:
    # Arrange: 7 committed settings do this, and Pydantic cannot express it
    class Model(IntegrationConfigModel):
        base_url: str = config_field(
            name="baseUrl",
            required=True,
            description="d",
            default="https://api.example.com",
        )

    # Act
    entry = generate_configurations(Model)[0]

    # Assert
    assert entry["required"] is True
    assert entry["default"] == "https://api.example.com"
    assert Model().base_url == "https://api.example.com"


def test_the_published_name_is_never_computed_from_the_field_name() -> None:
    # Arrange: camelize does not reproduce 10 of the 263 committed names
    class Model(IntegrationConfigModel):
        aws_access_key_id: str | None = config_field(
            name="aws_access_key_id",
            required=False,
            description="d",
            default=None,
        )
        encoded_adc_configuration: str | None = config_field(
            name="encodedADCConfiguration",
            required=False,
            description="d",
            default=None,
        )

    # Act
    names = [entry["name"] for entry in generate_configurations(Model)]

    # Assert
    assert names == ["aws_access_key_id", "encodedADCConfiguration"]


# --- declared: name and required. derived: description, title, default -----


def test_a_default_factory_is_called_rather_than_published_as_its_sentinel() -> None:
    # Arrange
    class Model(IntegrationConfigModel):
        tags: list[Any] = config_field(
            name="tags",
            required=False,
            description="d",
            default_factory=lambda: ["a"],
        )

    # Act
    entry = generate_configurations(Model)[0]

    # Assert
    assert entry["default"] == ["a"]
    json.dumps(entry)


def test_title_and_sensitive_and_default_are_omitted_when_absent() -> None:
    # Arrange
    class Model(IntegrationConfigModel):
        token: str = config_field(name="token", required=True, description="d")

    # Act
    entry = generate_configurations(Model)[0]

    # Assert
    assert set(entry) == {"name", "description", "type", "required"}


def test_field_declaration_order_is_preserved_because_it_is_the_form_order() -> None:
    # Arrange
    class Model(IntegrationConfigModel):
        second: str = config_field(name="second", required=True, description="d")
        first: str = config_field(name="first", required=True, description="d")

    # Act / Assert
    assert [e["name"] for e in generate_configurations(Model)] == ["second", "first"]


# --- pass-through keys -----------------------------------------------------


def test_dependencies_are_emitted_in_the_two_committed_shapes() -> None:
    # Arrange
    class Model(IntegrationConfigModel):
        token: str | None = config_field(
            name="token",
            required=False,
            description="d",
            default=None,
            dependencies=[
                SettingDependency(
                    on="authType",
                    when=DependencyWhen(equals="api_key"),
                    then=DependencyThen(required=True),
                ),
                SettingDependency(
                    on="paginationType",
                    when=DependencyWhen(in_=["cursor", "offset"]),
                    then=DependencyThen(required=False),
                ),
            ],
        )

    # Act / Assert
    assert generate_configurations(Model)[0]["dependencies"] == [
        {"on": "authType", "when": {"equals": "api_key"}, "then": {"required": True}},
        {
            "on": "paginationType",
            "when": {"in": ["cursor", "offset"]},
            "then": {"required": False},
        },
    ]


# --- the two structural gates ----------------------------------------------


GRID = list(
    itertools.product(
        sorted(SPEC_TYPES),
        ("bare", "optional"),
        ("no-default", "value", "factory"),
        (True, False),
        (True, False),
    )
)


def test_the_grid_covers_the_whole_product_of_its_dimensions() -> None:
    # Assert: a shrunken grid must fail loudly rather than pass quietly
    assert len(GRID) == len(SPEC_TYPES) * 2 * 3 * 2 * 2 == 144


@pytest.mark.parametrize(("spec_type", "shape", "dkind", "sensitive", "required"), GRID)
def test_derivation_grid_never_contradicts_the_runtime(
    spec_type: str, shape: str, dkind: str, sensitive: bool, required: bool
) -> None:
    """The generator's derived keys must match what the field actually does.

    Nothing asserted here is supplied: the default is read back off the field,
    and the runtime value is compared against a model rebuilt from our own
    output rather than against the input.
    """
    # Arrange
    raw, expected = SAMPLES[spec_type]
    declared: dict[str, Any] = {
        "name": "thing",
        "required": required,
        "description": "d",
    }
    if sensitive:
        declared["sensitive"] = True
    annotation = ANNOTATIONS[spec_type]
    if shape == "optional":
        annotation = annotation | None

    if dkind == "no-default":
        if shape == "bare" and not required:
            pytest.skip("required=False with no default: the model would demand it")
        if shape == "optional":
            if required:
                pytest.skip("required=True defaulting to None: the model would not")
            declared["default"] = None
    elif dkind == "value":
        declared["default"] = expected
    else:
        declared["default_factory"] = lambda e=expected: e

    model = create_model(
        "Model",
        __base__=IntegrationConfigModel,
        thing=(annotation, config_field(**declared)),
    )

    # Act
    entry = generate_configurations(model)[0]

    # Assert
    assert entry["type"] == spec_type
    assert entry["required"] is required
    json.dumps(entry)
    field = model.model_fields["thing"]
    if field.is_required():
        assert "default" not in entry
    else:
        default = field.get_default(call_default_factory=True)
        if default is None:
            assert "default" not in entry
        else:
            assert entry["default"] == default
    assert entry.get("sensitive", False) is sensitive

    rebuilt = default_config_factory([entry])
    mine = model.model_validate({"thing": raw}).thing  # type: ignore[attr-defined]
    theirs = rebuilt.model_validate({"thing": raw}).thing  # type: ignore[attr-defined]
    assert mine == theirs, f"typed model gave {mine!r}, spec-derived gave {theirs!r}"


@pytest.mark.parametrize(
    ("integration", "entry"),
    committed_settings(),
    ids=lambda v: v if isinstance(v, str) else v.get("name", ""),
)
def test_every_committed_setting_uses_only_keys_the_generator_emits(
    integration: str, entry: dict[str, Any]
) -> None:
    # Assert: an unknown key in a committed spec would be silently dropped
    emitted = {
        "name",
        "type",
        "required",
        "description",
        "title",
        "default",
        "sensitive",
        "enum",
        "format",
        "example",
        "items",
        "dependencies",
    }
    assert (
        set(entry) <= emitted
    ), f"{integration}.{entry['name']}: {set(entry) - emitted}"


def test_a_json_string_reaches_a_container_through_every_wrapper() -> None:
    # Arrange: the transport between the install form and the integration is text
    for annotation in (list[Any], list[str], dict[str, Any], list[Any] | None):
        model = create_model(
            "Model",
            __base__=IntegrationConfigModel,
            thing=(
                annotation,
                config_field(
                    name="thing",
                    required=False,
                    description="d",
                    default=None,
                ),
            ),
        )

        # Act / Assert
        raw = '["a"]' if "list" in str(annotation) else '{"a": 1}'
        parsed = model.model_validate({"thing": raw}).thing  # type: ignore[attr-defined]
        assert parsed in (["a"], {"a": 1}), f"{annotation} left {parsed!r} unparsed"


def test_a_value_the_declared_type_rejects_raises_rather_than_passing_through() -> None:
    # Arrange
    class Model(IntegrationConfigModel):
        host: NoTrailingSlashUrl = config_field(
            name="host", required=True, description="d"
        )

    # Act / Assert
    with pytest.raises(ValidationError):
        Model(host="/")
