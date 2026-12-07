# Testing

An integration has two test layers:

| Layer | Folder | Runs with | What it proves |
|---|---|---|---|
| Unit tests | `tests/` | `make test` | Each client, exporter, enricher, processor and helper works on its own, with the client mocked |
| Integration tests | `integration_tests/` (optional, recommended) | `make test/integration` | A full resync, from mocked vendor HTTP to Port entities, using the real mapping |

The mock-backed `validation/` folder is a separate check owned by the `validate-integration-change` skill.

## The `tests/<pkg>/` mirror

Unit tests mirror the package **including the package folder**, so every source file has one obvious test file:

```
<pkg>/                                         tests/
├── clients/                                   ├── conftest.py
│   ├── auth/api_key_authenticator.py          ├── test_sample.py              # from make new
│   └── http/acme_client.py                    └── <pkg>/
├── core/                                          ├── clients/
│   ├── registry.py                                │   ├── auth/test_api_key_authenticator.py
│   ├── resync.py                                  │   └── http/test_acme_client.py
│   └── exporters/                                 ├── core/
│       ├── abstract_enricher.py                   │   ├── test_registry.py
│       └── project/                               │   ├── test_resync.py
│           ├── exporter.py                        │   └── exporters/
│           └── enrichers.py                       │       ├── test_abstract_enricher.py
├── webhook/webhook_processors/                    │       └── project/
│   └── project_webhook_processor.py               │           ├── test_exporter.py
└── helpers/utils.py                               │           └── test_enrichers.py
                                                   ├── webhook/webhook_processors/
                                                   │   └── test_project_webhook_processor.py
                                                   └── helpers/test_utils.py
```

Add an `__init__.py` to each test folder, because pytest needs unique module names across folders that both contain a `test_exporter.py`.

## conftest.py template

`tests/conftest.py` initialises a mocked Ocean context so `ocean.integration_config` works, and resets the client factory cache between tests.

```python
# tests/conftest.py
from typing import Any, Generator
from unittest.mock import MagicMock

import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

TEST_INTEGRATION_CONFIG: dict[str, Any] = {
    "acme_base_url": "https://api.acme.test",
    "acme_api_key": "test-api-key",
    "webhook_secret": "test-webhook-secret",
}


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    try:
        app = MagicMock()
        app.config.integration.config = TEST_INTEGRATION_CONFIG
        app.integration_router = MagicMock()
        app.port_client = MagicMock()
        app.base_url = "https://baseurl.test"
        initialize_port_ocean_context(app)
    except PortOceanContextAlreadyInitializedError:
        pass


@pytest.fixture(autouse=True)
def reset_client_cache() -> Generator[None, None, None]:
    from <pkg>.clients import client_factory

    client_factory._clients.clear()
    yield
    client_factory._clients.clear()


@pytest.fixture
def mock_client() -> MagicMock:
    """A client with generic methods only, for exporter tests."""
    client = MagicMock()
    client.send_api_request = MagicMock()
    client.send_paginated_request = MagicMock()
    return client
```

The config keys must match `spec.json` configuration names in snake_case.

## Unit test patterns

`pyproject.toml` sets `asyncio_mode = "auto"`, so async tests need no marker.

### Client

Patch the shared HTTP client, not the vendor. Cover success, 404 (ignored), 403 (`MissingScopeError`), 5xx (raised) and pagination edge cases: an empty first page, the last page, and a missing next cursor.

```python
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from <pkg>.clients.http.acme_client import AcmeClient
from <pkg>.clients.auth.api_key_authenticator import ApiKeyAuthenticator
from <pkg>.helpers.exceptions import MissingScopeError


def _response(status: int, json: object = None) -> httpx.Response:
    return httpx.Response(status, json=json, request=httpx.Request("GET", "https://api.acme.test"))


@pytest.fixture
def client() -> AcmeClient:
    return AcmeClient("https://api.acme.test", ApiKeyAuthenticator("key"))


async def test_send_api_request_returns_json(client: AcmeClient) -> None:
    with patch.object(client.http_client, "request", AsyncMock(return_value=_response(200, {"id": "1"}))):
        assert await client.send_api_request("projects/1") == {"id": "1"}


async def test_404_is_ignored(client: AcmeClient) -> None:
    with patch.object(client.http_client, "request", AsyncMock(return_value=_response(404))):
        assert await client.send_api_request("projects/missing") == {}


async def test_403_raises_missing_scope(client: AcmeClient) -> None:
    with patch.object(client.http_client, "request", AsyncMock(return_value=_response(403))):
        with pytest.raises(MissingScopeError, match="projects"):
            await client.send_api_request("projects")


async def test_pagination_stops_on_last_page(client: AcmeClient) -> None:
    pages = [_response(200, {"items": [{"id": 1}], "next": "c2"}), _response(200, {"items": [{"id": 2}], "next": None})]
    with patch.object(client.http_client, "request", AsyncMock(side_effect=pages)):
        batches = [b async for b in client.send_paginated_request("projects")]
    assert batches == [[{"id": 1}], [{"id": 2}]]
```

### Exporter

Mock the client's generic methods. Assert the endpoint and params the exporter sends, and the items it yields.

```python
from typing import Any, AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

from <pkg>.core.exporters.project import ProjectExporter, ListProjectOptions, SingleProjectOptions


async def test_get_resources_passes_endpoint_and_params(mock_client: MagicMock) -> None:
    calls: list[tuple[Any, ...]] = []

    async def paginated(endpoint: str, **kwargs: Any) -> AsyncGenerator[list[dict[str, Any]], None]:
        calls.append((endpoint, kwargs))
        yield [{"id": 1}, {"id": 2}]

    mock_client.send_paginated_request = paginated
    batches = [b async for b in ProjectExporter(mock_client).get_resources(ListProjectOptions(include_archived=True))]

    assert batches == [[{"id": 1}, {"id": 2}]]
    assert calls == [("projects", {"params": {"archived": "true"}})]


async def test_get_resource_returns_none_when_missing(mock_client: MagicMock) -> None:
    mock_client.send_api_request = AsyncMock(return_value={})
    assert await ProjectExporter(mock_client).get_resource(SingleProjectOptions(project_id="x")) is None
```

### Enrichers

Test each enricher's `enrich()` returns one dict per item, in order, and test the exporter's `_enrich()` once for selection, `__<name>` namespacing, and failure isolation (one enricher raises, the batch still comes back).

### Registry and resync engine

- Every `ObjectKind` member has a `KIND_REGISTRY` entry, or is covered by `FALLBACK_SPEC`.
- `build_options` turns a sample resource config into the expected options.
- `resync_kind` yields nothing and doesn't raise for an unknown kind or when `enabled_when` returns False.
- `incremental_resync_kind` yields nothing for kinds with `incremental=False`.

### Webhook processors

Cover all of `should_process_event`, `get_matching_kinds`, `authenticate` (a valid signature and an invalid one), `validate_payload` (a valid payload and one missing a field) and `handle_event` (upsert and delete). `validate_payload` must check exactly the fields `handle_event` reads. See [webhook-patterns.md](webhook-patterns.md).

```python
from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent


def _event(payload: dict) -> WebhookEvent:
    return WebhookEvent(trace_id="t", payload=payload, headers={"x-acme-signature": "..."})


async def test_validate_payload_rejects_missing_id() -> None:
    event = _event({"event": "project.created", "project": {}})
    assert await ProjectWebhookProcessor(event).validate_payload(event.payload) is False
```

## Integration tests

`integration_tests/` boots the real integration with Ocean's harness (`port_ocean/integration_testing/`). Vendor HTTP goes through an `InterceptTransport` that you control, and Port is mocked. A test triggers a resync and asserts on the entities Port would receive. Use github's `integration_tests/` as the reference.

```
integration_tests/
├── conftest.py          # sys.path + reset caches
├── mocks/payloads.py    # vendor response builders (can load .port/examples)
└── test_integration_resync.py
```

```python
# integration_tests/conftest.py
import os
import sys
from collections.abc import Iterator

import pytest

INTEGRATION_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if INTEGRATION_PATH not in sys.path:
    sys.path.insert(0, INTEGRATION_PATH)


@pytest.fixture(autouse=True)
def _reset_client_cache() -> Iterator[None]:
    from <pkg>.clients import client_factory

    client_factory._clients.clear()
    yield
    client_factory._clients.clear()
```

```python
# integration_tests/test_integration_resync.py
from typing import Any

from port_ocean.integration_testing import BaseIntegrationTest, InterceptTransport, ResyncResult

from integration_tests.mocks.payloads import project, finding


class TestAcmeResync(BaseIntegrationTest):
    def create_third_party_transport(self) -> InterceptTransport:
        t = InterceptTransport(strict=True)               # unmatched requests fail the test
        t.add_route("GET", "/projects", {"json": {"items": [project("p1")], "next": None}})
        t.add_route("GET", r"/projects/p1/findings", {"json": {"items": [finding("f1")], "next": None}})
        return t

    def create_mapping_config(self) -> dict[str, Any]:
        return load_default_mapping()                     # .port/resources/port-app-config.yml as a dict

    def create_integration_config(self) -> dict[str, Any]:
        return {
            "integration": {
                "identifier": "acme-test",
                "type": "acme",
                "config": {"acme_base_url": "https://api.acme.test", "acme_api_key": "k"},
            }
        }

    async def test_resync_creates_entities(self, resync: ResyncResult) -> None:
        assert not resync.errors
        by_bp = {e["blueprint"]: e for e in resync.upserted_entities}
        assert by_bp["acmeFinding"]["relations"]["project"] == "p1"
```

Notes:
- `add_route(method, url_pattern, response)` treats a pattern containing regex characters as a regex. A response can be a dict (`status_code`, `json`, `headers`), an `httpx.Response`, or a callable for cursor paging.
- Use `strict=True` while writing the test, so a request you didn't mock fails loudly. `transport.calls_for("/projects")` lets you assert how many calls were made (for example, page counts).
- Test the **default** mapping from `.port/resources/port-app-config.yml`, so a broken JQ expression or blueprint mismatch shows up here.
- Override `get_port_search_entities_response()` to test that stale entities are deleted.
- `make test` runs only `./tests` (through `addopts`). Run `make test/integration` for this folder.

## Running

```bash
cd integrations/<name>
make test               # unit tests
make test/integration   # harness tests (if integration_tests/ exists)
make lint
```

## Checklist

- [ ] `tests/<pkg>/` mirrors `<pkg>/`, with one test file per source file and `__init__.py` in each folder
- [ ] `tests/conftest.py` mocks the Ocean context with snake_case config keys and resets the client factory
- [ ] Client tests cover 200, 404, 403, 5xx and pagination edge cases
- [ ] Every exporter has `get_resource` and `get_resources` tests that assert endpoints and params
- [ ] The registry covers every kind, and the engine handles unknown and disabled kinds
- [ ] Webhook processors cover all five methods, including bad signatures and invalid payloads
- [ ] `integration_tests/` resyncs with the default mapping and asserts entities and relations
