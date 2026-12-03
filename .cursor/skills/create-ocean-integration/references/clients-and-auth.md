# Clients and authentication

This page covers the `<pkg>/clients/` layer: the base client, the client factory, authenticators, and handling errors (including 403). For where these files live, see [structure.md](structure.md).

## The rule

A client is **transport-generic**. It sends requests, handles auth, pages, rate limits and errors. It knows nothing about resources.

| Client has | Client never has |
|---|---|
| `send_api_request(endpoint, ...)` | `get_projects()`, `get_issues()`, `get_users()` |
| `send_paginated_request(endpoint, ...)` | Endpoint paths for specific resources |
| Auth headers, rate limiting, retries, error handling | Data transformation or enrichment |

Endpoint paths and resource logic belong in exporters ([exporters-and-registry.md](exporters-and-registry.md)). A new resource type means a new exporter, never a new client method.

```python
# WRONG: resource methods on the client
class AcmeClient(BaseClient):
    async def get_projects(self): ...      # belongs in ProjectExporter

# RIGHT: the exporter passes the endpoint to a generic method
class ProjectExporter(AbstractExporter[AcmeClient]):
    async def get_resources(self, options):
        async for batch in self.client.send_paginated_request(PROJECTS_ENDPOINT, params=...):
            yield batch
```

## Layout

```
<pkg>/clients/
├── client_factory.py        # the only place clients are built
├── http/
│   ├── base_client.py       # ABC: request, errors, pagination mechanics
│   └── <name>_client.py     # vendor specifics: page params, data key, error shape
├── graphql/                 # optional: <name>_graphql_client.py → execute / execute_paginated
├── auth/
│   ├── abstract_authenticator.py
│   └── <method>_authenticator.py   # one per auth method (api_key, oauth, basic, app)
├── sdk/                     # optional: wrapper around a vendor SDK; async calls, SDK types stay out of exporters
├── rate_limiter.py          # optional; in-process <Name>RateLimiter (no core types)
└── rate_limit_wrapper.py    # optional; <Name>RateLimitWrapper(RateLimitWrapper), owns the limiter
```

## Base client

Use Ocean's shared `http_async_client` (an `OceanAsyncClient` with retries built in). Don't create your own `httpx.AsyncClient`.

```python
# <pkg>/clients/http/base_client.py
from abc import ABC, abstractmethod
from typing import Any, AsyncGenerator

import httpx
from loguru import logger
from port_ocean.utils import http_async_client

from <pkg>.clients.auth.abstract_authenticator import AbstractAuthenticator
from <pkg>.helpers.exceptions import MissingScopeError
from <pkg>.helpers.utils import IgnoredError


class BaseClient(ABC):
    def __init__(self, base_url: str, authenticator: AbstractAuthenticator) -> None:
        self.base_url = base_url.rstrip("/")
        self.authenticator = authenticator
        self.http_client = http_async_client

    async def send_api_request(
        self,
        endpoint: str,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
        ignored_errors: list[IgnoredError] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        try:
            response = await self.http_client.request(
                method=method,
                url=url,
                params=params,
                json=json_data,
                headers=await self.authenticator.get_headers(),
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            if self._should_ignore(e, endpoint, ignored_errors):
                return {}
            if e.response.status_code == 403:
                raise MissingScopeError(endpoint, self.required_scope(endpoint)) from e
            logger.error(
                f"{method} {endpoint} failed with {e.response.status_code}: {e.response.text}"
            )
            raise

    @abstractmethod
    def send_paginated_request(
        self, endpoint: str, params: dict[str, Any] | None = None, **kwargs: Any
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Implement the documented pagination. See pagination-patterns.md."""
```

The vendor client (`<name>_client.py`) subclasses `BaseClient` and implements `send_paginated_request` the way the docs describe it ([pagination-patterns.md](pagination-patterns.md)). Rate limiting wraps the request call ([rate-limiting-patterns.md](rate-limiting-patterns.md)). Take page sizes and limits from the [API evidence](api-evidence.md); don't guess them.

## Authenticators

Each auth method is one class that returns headers. The client calls `get_headers()` before each request, so tokens can refresh without the client knowing.

```python
# <pkg>/clients/auth/abstract_authenticator.py
class AbstractAuthenticator(ABC):
    @abstractmethod
    async def get_headers(self) -> dict[str, str]: ...


# <pkg>/clients/auth/api_key_authenticator.py
class ApiKeyAuthenticator(AbstractAuthenticator):
    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    async def get_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}


# <pkg>/clients/auth/oauth_authenticator.py
class OAuthClientCredentialsAuthenticator(AbstractAuthenticator):
    def __init__(self, token_url: str, client_id: str, client_secret: str) -> None:
        ...
        self._token: str | None = None
        self._expires_at: float = 0
        self._lock = asyncio.Lock()

    async def get_headers(self) -> dict[str, str]:
        async with self._lock:                       # one refresh at a time
            if self._token is None or time.time() > self._expires_at - 60:
                await self._refresh()
        return {"Authorization": f"Bearer {self._token}"}
```

Guidelines:
- Use the exact header name and scheme from the docs, such as `Bearer`, `Token` or `X-API-Key`.
- Refresh tokens before they expire, under a lock, so concurrent requests don't all refresh at once.
- If the integration supports several methods (for example PAT or GitHub App), the factory picks the authenticator from config. The client doesn't branch on auth type.
- Never log tokens or full auth headers.

## Client factory

Clients are created **only** in `client_factory.py`. Exporters, the resync engine, webhook processors and actions get their client from the factory. The factory reads `ocean.integration_config`. Config keys are camelCase in `spec.json` and snake_case here (`acmeApiKey` becomes `ocean.integration_config["acme_api_key"]`).

```python
# <pkg>/clients/client_factory.py
from port_ocean.context.ocean import ocean

_clients: dict[str, AcmeClient] = {}


def _build_authenticator() -> AbstractAuthenticator:
    config = ocean.integration_config
    if config.get("acme_client_id"):
        return OAuthClientCredentialsAuthenticator(
            token_url=f"{config['acme_base_url']}/oauth/token",
            client_id=config["acme_client_id"],
            client_secret=config["acme_client_secret"],
        )
    return ApiKeyAuthenticator(config["acme_api_key"])


def create_acme_client() -> AcmeClient:
    if "http" not in _clients:
        _clients["http"] = AcmeClient(
            base_url=ocean.integration_config["acme_base_url"],
            authenticator=_build_authenticator(),
        )
    return _clients["http"]
```

Keep the cache at module level (or a class attribute) so tests can clear it. github's `integration_tests/conftest.py` calls `client_factory._clients.clear()` before and after each test.

## Error handling

| Status | What to do |
|---|---|
| 404 on a get-one or child-list call | Ignore it: log a warning and return `{}` or `[]`. The resource is usually gone. |
| 401 | Raise. The credentials are wrong, so the whole resync should fail loudly. |
| 403 | Raise `MissingScopeError` with a clear, actionable message (see below). |
| 429 | Handled by the rate limiter or Ocean's retry. Don't add a hand-written retry loop. |
| 5xx | Raise after Ocean's built-in retries. |
| Endpoint-specific cases | Pass `ignored_errors=[IgnoredError(status=..., message=...)]` from the exporter. |

```python
# <pkg>/helpers/utils.py
class IgnoredError(NamedTuple):
    status: int
    message: str
```

### 403 and missing scopes

A 403 almost always means the token is missing a scope. The message must tell the user how to fix it:

```python
# <pkg>/helpers/exceptions.py
class MissingScopeError(Exception):
    def __init__(self, endpoint: str, scope: str | None) -> None:
        scope_hint = f"the '{scope}' scope" if scope else "the required permissions"
        super().__init__(
            f"Permission denied for {endpoint}. Grant the token {scope_hint}. "
            f"See {DOCS_PERMISSIONS_URL} for the minimum permissions per kind."
        )
```

- Name the endpoint that failed and the scope that's missing. Take the endpoint-to-scope mapping from the [API evidence](api-evidence.md).
- Link to the vendor's or Port's permissions docs.
- **Degrade per kind, not per resync.** A 403 on one kind fails that kind only, and the other kinds keep syncing. For optional child calls (enrichers, per-item lookups), log the missing scope and skip the data instead of raising. See the enrichment rules in [structure.md](structure.md#enrichment).
- Declare the same scopes in each ResourceConfig's `probe_permissions` so the permission probe reports them before a resync runs.

## Checklist

- [ ] The client has only generic methods (`send_api_request`, `send_paginated_request`, or `execute` / `execute_paginated` for GraphQL)
- [ ] The client uses `http_async_client`, not a new `httpx.AsyncClient`
- [ ] There is one authenticator per auth method, and the header format matches the docs
- [ ] Tokens refresh under a lock and are never logged
- [ ] Every client is created through `client_factory.py`, and the cache can be cleared in tests
- [ ] 404 is ignored where it makes sense, 401 raises, 403 raises `MissingScopeError` with the scope and a docs link
- [ ] Page size and limits come from the API evidence
