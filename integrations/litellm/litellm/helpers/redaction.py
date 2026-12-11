from typing import Any

from port_ocean.core.ocean_types import RAW_ITEM

# Field names from the LiteLLM 1.113.1 OpenAPI schemas that carry credentials.
# Matched exactly so names such as token_url are kept.
SECRET_FIELDS = frozenset(
    {
        "auth",
        "auth_value",
        "aws_access_key_id",
        "aws_secret_access_key",
        "aws_session_token",
        "body",
        "client_private_key",
        "client_private_key_id",
        "client_secret",
        "credentials",
        "env",
        "env_vars",
        "headers",
        "keys",
        "query_params",
        "securitySchemes",
        "signatures",
        "static_headers",
    }
)


def strip_secret_fields(item: RAW_ITEM) -> RAW_ITEM:
    stripped = _strip(item)
    if not isinstance(stripped, dict):
        return {}
    return stripped


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip(child)
            for key, child in value.items()
            if key not in SECRET_FIELDS
        }
    if isinstance(value, list):
        return [_strip(child) for child in value]
    return value
