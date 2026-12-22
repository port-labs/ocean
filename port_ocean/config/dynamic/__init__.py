"""Settings models generated from, and generating, ``.port/spec.json``.

``registry`` is what a spec type and a spec key are, ``spec`` is the shape of a
committed entry, and ``model`` is both conversions between them. Importing from
this package gets all three.
"""

from port_ocean.config.dynamic.model import (
    DynamicIntegrationConfig,
    IntegrationSettingsModel,
    config_field,
    default_config_factory,
    dynamic_parse,
    generate_configurations,
    spec_entry,
)
from port_ocean.config.dynamic.registry import (
    PASS_THROUGH_KEYS,
    SPEC_KEY_ORDER,
    SPEC_KEYS,
    SPEC_TYPES,
    NoTrailingSlashUrl,
    SpecKey,
    SpecType,
    field_shape,
    spec_type_of,
    unwrap_optional,
)
from port_ocean.config.dynamic.spec import (
    Configuration,
    DependencyThen,
    DependencyWhen,
    SettingDependency,
)

__all__ = [
    "Configuration",
    "DependencyThen",
    "DependencyWhen",
    "DynamicIntegrationConfig",
    "IntegrationSettingsModel",
    "NoTrailingSlashUrl",
    "PASS_THROUGH_KEYS",
    "SPEC_KEYS",
    "SPEC_KEY_ORDER",
    "SPEC_TYPES",
    "SettingDependency",
    "SpecKey",
    "SpecType",
    "config_field",
    "default_config_factory",
    "dynamic_parse",
    "field_shape",
    "generate_configurations",
    "spec_entry",
    "spec_type_of",
    "unwrap_optional",
]
