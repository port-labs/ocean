import re
from typing import Any, Final
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from port_ocean.core.ocean_types import RAW_ITEM

# Each record is reduced to the fields listed for its kind before Ocean sees it.
# Ocean sends raw records to Port as mapping examples, so a field that is not
# listed here never leaves the integration, including fields a later proxy
# version adds. Field names come from the LiteLLM 1.113.1 OpenAPI schemas.
#
# A rule is one of:
#   KEEP      the value as the proxy sent it
#   URL       a URL string, with credentials removed by `redact_url`
#   FREE_FORM a user-defined object: kept, minus keys that name a secret
#   a dict    an object, reduced to these fields
#   [a dict]  a list of objects, each reduced to these fields
KEEP: Final = "keep"
URL: Final = "url"
FREE_FORM: Final = "free_form"
type Rule = str | dict[str, Rule] | list[dict[str, Rule]]

_A2A_INTERFACE: Final[dict[str, Rule]] = {
    "url": URL,
    "transport": KEEP,
    "protocolBinding": KEEP,
    "protocolVersion": KEEP,
}

# The agent card, without securitySchemes, security, and signatures.
AGENT_CARD_FIELDS: Final[dict[str, Rule]] = {
    "name": KEEP,
    "description": KEEP,
    "url": URL,
    "version": KEEP,
    "protocolVersion": KEEP,
    "preferredTransport": KEEP,
    "documentationUrl": URL,
    "iconUrl": URL,
    "provider": {"organization": KEEP, "url": URL},
    "capabilities": {
        "streaming": KEEP,
        "pushNotifications": KEEP,
        "stateTransitionHistory": KEEP,
    },
    "defaultInputModes": KEEP,
    "defaultOutputModes": KEEP,
    "supportsAuthenticatedExtendedCard": KEEP,
    "additionalInterfaces": [_A2A_INTERFACE],
    "supportedInterfaces": [_A2A_INTERFACE],
    "skills": [
        {
            "id": KEEP,
            "name": KEEP,
            "description": KEEP,
            "tags": KEEP,
            "examples": KEEP,
            "inputModes": KEEP,
            "outputModes": KEEP,
        }
    ],
}

# Which resources the agent may use; verification_tokens are left out.
OBJECT_PERMISSION_FIELDS: Final[dict[str, Rule]] = {
    "object_permission_id": KEEP,
    "mcp_servers": KEEP,
    "mcp_access_groups": KEEP,
    "mcp_toolsets": KEEP,
    "mcp_tool_permissions": KEEP,
    "mcp_tool_search_enabled": KEEP,
    "blocked_tools": KEEP,
    "models": KEEP,
    "agents": KEEP,
    "agent_access_groups": KEEP,
    "skills": KEEP,
    "search_tools": KEEP,
    "vector_stores": KEEP,
    "apps": KEEP,
}

# Left out: keys (virtual-key tokens), static_headers, extra_headers,
# kill_switch (webhook auth), and identity (Entra ID configuration).
AGENT_FIELDS: Final[dict[str, Rule]] = {
    "agent_id": KEEP,
    "agent_name": KEEP,
    "enabled": KEEP,
    "execution_mode": KEEP,
    "agent_card_params": AGENT_CARD_FIELDS,
    # The proxy replaces provider credentials here before answering, and the
    # remaining keys are the agent's own settings, such as model and labels.
    "litellm_params": FREE_FORM,
    "object_permission": OBJECT_PERMISSION_FIELDS,
    "access_group_ids": KEEP,
    "tpm_limit": KEEP,
    "rpm_limit": KEEP,
    "session_tpm_limit": KEEP,
    "session_rpm_limit": KEEP,
    "spend": KEEP,
    "identity_managed": KEEP,
    "jwt_auth_configured": KEEP,
    "created_at": KEEP,
    "created_by": KEEP,
    "updated_at": KEEP,
    "updated_by": KEEP,
}

# Left out: credentials, static_headers, extra_headers, env, env_vars, command,
# args (a stdio command line can hold tokens), the OAuth and token-exchange
# settings, and health_check_error, whose text can quote the upstream request.
MCP_SERVER_FIELDS: Final[dict[str, Rule]] = {
    "server_id": KEEP,
    "server_name": KEEP,
    "alias": KEEP,
    "description": KEEP,
    "url": URL,
    "source_url": URL,
    "transport": KEEP,
    "auth_type": KEEP,
    "approval_status": KEEP,
    "status": KEEP,
    "last_health_check": KEEP,
    "mcp_info": {"server_name": KEEP, "description": KEEP, "is_public": KEEP},
    "mcp_access_groups": KEEP,
    "teams": KEEP,
    "allowed_tools": KEEP,
    "pinned_tools": KEEP,
    "tool_name_to_display_name": KEEP,
    "tool_name_to_description": KEEP,
    "available_on_public_internet": KEEP,
    "allow_all_keys": KEEP,
    "is_byok": KEEP,
    "timeout": KEEP,
    "rpm": KEEP,
    "max_concurrent_requests": KEEP,
    "submitted_by": KEEP,
    "submitted_at": KEEP,
    "reviewed_at": KEEP,
    "created_at": KEEP,
    "created_by": KEEP,
    "updated_at": KEEP,
    "updated_by": KEEP,
}

SKILL_FIELDS: Final[dict[str, Rule]] = {
    "id": KEEP,
    "display_title": KEEP,
    "description": KEEP,
    "source": KEEP,
    "type": KEEP,
    "latest_version": KEEP,
    "created_at": KEEP,
    "updated_at": KEEP,
}

# `value` is added by the memory exporter only when the selector asks for it.
MEMORY_FIELDS: Final[dict[str, Rule]] = {
    "memory_id": KEEP,
    "key": KEEP,
    "user_id": KEEP,
    "team_id": KEEP,
    "metadata": FREE_FORM,
    "created_at": KEEP,
    "created_by": KEEP,
    "updated_at": KEEP,
    "updated_by": KEEP,
}


def keep_fields(item: RAW_ITEM, fields: dict[str, Rule]) -> RAW_ITEM:
    """Return only the listed fields of `item`, applying each field's rule."""
    return {
        key: kept
        for key, rule in fields.items()
        if key in item and (kept := _apply(item[key], rule)) is not _DROP
    }


_DROP: Final = object()


def _apply(value: Any, rule: Rule) -> Any:
    if value is None:
        return None
    if rule == KEEP:
        return value
    if rule == URL:
        return redact_url(value) if isinstance(value, str) else _DROP
    if rule == FREE_FORM:
        return _without_secret_keys(value)
    if isinstance(rule, dict):
        # A value of another shape could hold anything, so it is left out.
        return keep_fields(value, rule) if isinstance(value, dict) else _DROP
    if isinstance(rule, list):
        if not isinstance(value, list):
            return _DROP
        return [
            keep_fields(child, rule[0]) for child in value if isinstance(child, dict)
        ]
    return _DROP


def _without_secret_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _without_secret_keys(child)
            for key, child in value.items()
            if not (isinstance(key, str) and _secret_name(key))
        }
    if isinstance(value, list):
        return [_without_secret_keys(child) for child in value]
    return value


def _secret_name(name: str) -> bool:
    """Whether a key in a user-defined object names a credential."""
    normalized = name.lower().replace("-", "_")
    return (
        normalized in _SECRET_NAMES
        or normalized.endswith(("_token", "_key", "_secret", "_password"))
        or any(part in normalized for part in _SECRET_PARTS)
    )


_SECRET_NAMES: Final = frozenset(
    {
        "auth",
        "authorization",
        "body",
        "cookie",
        "credential",
        "credentials",
        "env",
        "headers",
        "key",
        "keys",
        "password",
        "secret",
        "token",
    }
)
_SECRET_PARTS: Final = (
    "api_key",
    "apikey",
    "access_key",
    "private_key",
    "secret",
    "password",
    "credential",
)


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


# Lowercase words joined by - or _, such as a workspace or project slug.
_SLUG = re.compile(r"[a-z0-9]{1,20}(?:[-_][a-z0-9]{1,20})+")


def _secret_segment(value: str) -> bool:
    if not value or _UUID.match(value):
        return False
    if value.startswith(("sk-", "sk_")):
        return True
    # A long readable slug is a name, not a token, so it is kept.
    return (
        len(value) >= 32
        and re.fullmatch(r"[A-Za-z0-9_\-+/=]+", value) is not None
        and not _SLUG.fullmatch(value)
    )
