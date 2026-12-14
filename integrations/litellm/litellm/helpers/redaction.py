import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from port_ocean.core.ocean_types import RAW_ITEM

# Field names from the LiteLLM 1.113.1 OpenAPI schemas that carry credentials.
# `args` is an MCP stdio launch command line, which can hold tokens.
# Matched exactly so names such as token_url are kept.
SECRET_FIELDS = frozenset(
    {
        "auth",
        "auth_value",
        "aws_access_key_id",
        "aws_secret_access_key",
        "aws_session_token",
        "args",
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
        "verification_tokens",
    }
)


def strip_secret_fields(item: RAW_ITEM) -> RAW_ITEM:
    stripped = _strip(item)
    if not isinstance(stripped, dict):
        return {}
    return stripped


_SECRET_QUERY_NAMES = frozenset(
    {
        "access_key",
        "access_token",
        "api_key",
        "apikey",
        "auth",
        "credential",
        "credentials",
        "id_token",
        "key",
        "password",
        "refresh_token",
        "secret",
        "sig",
        "signature",
        "token",
    }
)
_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def redact_url(url: str) -> str:
    """Drop userinfo, secret query parameters, and secret-looking path segments."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return url
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    if parts.port is not None:
        host = f"{host}:{parts.port}"
    path = "/".join(
        "redacted" if _secret_segment(segment) else segment
        for segment in parts.path.split("/")
    )
    query = urlencode(
        [
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if not _secret_query_name(key) and not _secret_segment(value)
        ]
    )
    return urlunsplit((parts.scheme, host, path, query, ""))


def _secret_query_name(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return (
        normalized in _SECRET_QUERY_NAMES
        or normalized.endswith("_token")
        or "secret" in normalized
        or "api_key" in normalized
    )


def _secret_segment(value: str) -> bool:
    if not value or _UUID.match(value):
        return False
    if value.startswith(("sk-", "sk_")):
        return True
    return len(value) >= 32 and re.fullmatch(r"[A-Za-z0-9_\-+/=]+", value) is not None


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
