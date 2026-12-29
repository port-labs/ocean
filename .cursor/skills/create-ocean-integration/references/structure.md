# Standard Ocean integration structure

This is the target layout for every Ocean integration: new integrations are built to it, and existing ones are refactored onto it. Other skills and references link here instead of restating it.

## Structure

```
integrations/<name>/                      # kebab-case directory
├── main.py                 # wiring only: lifecycle hooks, one @ocean.on_resync(), one @ocean.on_incremental_resync(), register_*() calls
├── integration.py          # thin: <Name>Integration(BaseIntegration) + AppConfigHandlerClass
├── debug_resync.py         # local resync entry point
├── debug_probe.py          # local probe entry point (only if a probe exists)
├── Makefile                # include ../_infra/Makefile
├── pyproject.toml  CHANGELOG.md  README.md  CONTRIBUTING.md  KNOWLEDGE.md  .env.example
├── .port/
│   ├── spec.json
│   ├── resources/{blueprints.json, port-app-config.yml}
│   └── examples/<kind>/a.json[, b.json]   # raw vendor payloads; published by the release workflow
├── <pkg>/                  # snake_case package; no code at the integration root
│   ├── kinds.py            # ObjectKind StrEnum: the only place kinds are defined
│   ├── config/
│   │   ├── selectors.py         # <Name><Kind>Selector(Selector)
│   │   ├── resources.py         # <Name><Kind>ResourceConfig(ResourceConfig), kind: Literal[ObjectKind.X], probe_permissions
│   │   └── port_app_config.py   # <Name>PortAppConfig(PortAppConfig)
│   ├── clients/
│   │   ├── client_factory.py    # cached/singleton client creation (one per client type)
│   │   ├── http/                # REST: base_client.py + <name>_client.py → send_api_request / send_paginated_request
│   │   ├── graphql/             # GraphQL: <name>_graphql_client.py → execute(query, variables) / execute_paginated(query, variables, path)
│   │   ├── auth/
│   │   ├── rate_limiter.py            # optional; in-process `<Name>RateLimiter` (concurrency, vendor headers, proactive pacing)
│   │   └── rate_limit_wrapper.py      # optional; `<Name>RateLimitWrapper(RateLimitWrapper)` — HTTP/Redis facade; owns the limiter
│   │
│   ├── core/
│   │   ├── registry.py          # KIND_REGISTRY: ObjectKind -> KindSpec(...)  — see "Kind registry" below
│   │   ├── resync.py            # resync_kind / incremental_resync_kind: the generic engine (spec lookup, enabled_when, client, exporter)
│   │   └── exporters/
│   │       ├── abstract_exporter.py   # AbstractExporter[ClientT]: get_resource(options) etc.
│   │       ├── abstract_enricher.py   # AbstractEnricher[ClientT]: name, enrich(items) -> fields per item  (only if any kind has enrichers)
│   │       └── <kind>/                # ONE FOLDER PER KIND
│   │           ├── __init__.py        # re-exports Exporter + options
│   │           ├── exporter.py        # <Kind>Exporter(AbstractExporter[<Name>Client]); endpoint paths as module constants
│   │           ├── options.py         # Single<Kind>Options / List<Kind>Options
│   │           ├── models.py          # optional: pydantic models of the vendor response for this kind
│   │           ├── queries.py         # optional: GraphQL / JQL / KQL / NRQL query templates for this kind
│   │           ├── enrichers.py       # optional: extra API calls that add data to items; registered in the exporter's `enrichers` dict
│   │           └── live_events.py     # optional: event names -> upsert/delete for this kind
│   ├── webhook/                 # only if live events are supported
│   │   ├── registry.py          # register_live_events(): static paths only
│   │   └── webhook_processors/
│   │       ├── abstract_webhook_processor.py   # real signature verification
│   │       └── <kind>_webhook_processor.py     # or one generic processor driven by core/registry.py
│   ├── probe/                   # optional: permission probe (@ocean.on_probe)
│   ├── actions/                 # optional: self-service executors
│   │   └── registry.py          # register_action_executors(): ocean.register_action_executor(...) per executor; called from main.py
│   └── helpers/{utils.py, exceptions.py, constants.py}
│
├── tests/                  # mirrors <pkg>/ WITH the prefix: tests/<pkg>/core/exporters/<kind>/test_exporter.py
│   └── conftest.py
├── integration_tests/      # optional: IntegrationTestHarness + mocks/ (github style)
└── validation/             # mock-backed validation (validate-integration-change skill), unless on the unsupported list
```

**Client transports are optional.** `http/` is the default. Add `graphql/`, `sdk/` (a wrapper around a vendor SDK) or any other transport only when the vendor API needs it, and add one folder per transport. Every transport follows the same Client rule below.

## Rules

| Topic | Rule |
|---|---|
| Kind dispatch | `main.py` has **one** `@ocean.on_resync()` and **one** `@ocean.on_incremental_resync()`, each a few lines that call `resync_kind` / `incremental_resync_kind` from `core/resync.py`, as aws-v3 does. The engine looks the kind up in `KIND_REGISTRY` (then `FALLBACK_SPEC`). A new kind is a new folder plus one registry entry, **never** an edit to `main.py`. A kind that doesn't fit the registry gets an explicit handler in `main.py` with a comment saying why. Live events are registered through a function (`register_live_events()`), not decorators. See [Dispatch](#dispatch). |
| Kinds | Every kind lives in `<pkg>/kinds.py` as an `ObjectKind` `StrEnum` member with a kebab-case value. Resource configs use `kind: Literal[ObjectKind.X]`. |
| Config models | Selectors, resource configs and the `PortAppConfig` live in `<pkg>/config/`. |
| Exporter base | `get_resource(options)` and `get_resources(options)`. Exporters receive a client and never build one. |
| Client | Transport-generic, never resource-specific: no `get_<resource>()` methods, whatever the transport. **http/** uses `http_async_client` / `OceanAsyncClient`. **graphql/** (optional) exposes `execute` / `execute_paginated` and handles GraphQL errors and cursor paging. **sdk/** (optional) wraps the vendor SDK, exposes async calls and keeps SDK types out of exporters. Every client is created through `client_factory.py`. |
| Options | Per-kind `options.py` with `Single<Kind>Options` / `List<Kind>Options`. Use Pydantic models |
| Models | Optional per-kind `models.py` holds pydantic models of the vendor response, used to validate or normalize before yielding. Exporters still yield `RAW_ITEM` dicts (`model.dict(by_alias=True)`), so mappings keep working against vendor field names. Models shared by several kinds go in `<pkg>/models.py`. |
| Enrichment | Optional per-kind `enrichers.py` holds steps that add data needing extra API calls (tags, policies, members, required checks). Each step is an `AbstractEnricher`. The exporter declares an `enrichers` dict (`name -> Enricher class`). The user turns them on through the selector's `enrichments` list, which reaches the exporter as `options.enrichments`. `AbstractExporter.get_resource` / `get_resources` run the selected ones after the base fetch, never the client or `main.py`. Nothing runs unless it is listed, so enrichment is off by default. Data we define (derived or joined from another call, such as teams) goes under a `__<name>` key so mappings can tell it apart from vendor fields. An enricher that only completes the vendor's own resource (a "get details" call) merges the vendor's fields into the item as-is, with no prefix. Enrichments shared by several kinds go in `<pkg>/enrichments/<feature>/`. See [Enrichment](#enrichment). |
| Constants and queries | **Query templates** (GraphQL / JQL / KQL / NRQL) go in that kind's `queries.py`, never in one shared file. **Shared literals** (default base URL, API version, header names, page size) go in `helpers/constants.py`. |
| Webhooks | Static paths only. `authenticate` does real signature verification. `validate_payload` checks exactly the fields `handle_event` reads. Events are declared in each kind's `live_events.py` and collected through the registry. |
| Probe | Set `probe_permissions` on each ResourceConfig, put the probe in `<pkg>/probe/` (`@ocean.on_probe`), and add `debug_probe.py`. |
| Examples | Raw vendor payloads go in `.port/examples/<kind>/a.json` only. There is no root `examples/`, because the release workflow uploads `examples/` next to `.port/spec.json` (`.github/workflows/release-integrations.yml`). |
| Naming | `<Kind>Exporter`, `<Kind>WebhookProcessor`, `<Name><Kind>ResourceConfig`, `<Name><Kind>Selector`, `<Name>PortAppConfig`. The directory is kebab-case and the package is snake_case. |
| Reuse core | Use `cache_iterator_result` (`port_ocean/utils/cache.py`), `semaphore_async_iterator` / `stream_async_iterators_tasks` (`port_ocean/utils/async_iterators.py`), `process_in_queue` (`port_ocean/utils/queue_utils.py`), `RateLimitWrapper` (`port_ocean/rate_limiting/rate_limit_wrapper.py`) and `RetryConfig` (`port_ocean/helpers/retry.py`). Don't copy them into the integration. |
| Release | Every change adds an intent file at `integrations/<name>/.ocean-release/<unique-name>.yaml`. |

## Kind registry

`<pkg>/core/registry.py` has one entry per kind. Only `exporter` and `build_options` are required. The other fields are opt-in.

```python
@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter]                        # required
    build_options: Callable[[ResourceConfig], Any]          # required: resource config -> List<Kind>Options
    client_type: ClientType = ClientType.HTTP               # which client the factory hands the exporter; one value per transport in clients/
    incremental: bool = False                               # True = this kind supports incremental sync; False = full resync only
    enabled_when: Callable[[], bool] | None = None          # deployment gating (on-prem vs SaaS, enterprise vs org, API version)
    live_events: LiveEvents | None = None                   # event names -> upsert/delete, from the kind's live_events.py

KIND_REGISTRY: dict[ObjectKind, KindSpec] = {...}
FALLBACK_SPEC: KindSpec | None = None                       # exporter for user-defined kinds (custom kinds)
```

`incremental` is only a flag. The strategy itself lives in the exporter, as a module constant built from core's `port_ocean/core/incremental/strategies.py` (`ServerSideTimestampStrategy`, `ClientSideCutoffStrategy`). The exporter reads the cursor with `active_incremental_cursor()` (`port_ocean/core/incremental/cursor_context.py`) and applies the strategy to its own request, e.g. github's `ISSUE_INCREMENTAL.merge_params(params, cursor)`.

The resync engine runs these steps for each kind:
1. **Resolve the spec:** registry, then `FALLBACK_SPEC`. If nothing matches, log "unsupported kind" and yield nothing.
2. **Check `enabled_when`.** If it returns False, log why and yield nothing.
3. **Run the exporter:** get the `client_type` client from `client_factory`, build options, and run the exporter.

Each optional field replaces ad-hoc code found in today's integrations:

| Field | Replaces | Example today |
|---|---|---|
| `enabled_when` | Early returns inside `main.py` handlers | sonarqube's `sonar_is_on_premise` checks |
| `FALLBACK_SPEC` | A catch-all handler with `if kind in SpecialHandling: return` guards | aws-v3 `get_exporter_metadata()` falling back to `CloudControlExporterMetadata.for_type(kind)` (`aws/core/exporters/exporter_metadata.py`) |

## Dispatch

`main.py` registers **one** resync handler and **one** incremental handler. Both delegate to the generic engine in `<pkg>/core/resync.py`, which finds the kind's `KindSpec`. This is the aws-v3 shape (`@ocean.on_resync()` calling `resync_from_resource_config`), and it avoids a decorator per kind.

```python
# main.py
@ocean.on_resync()
async def resync(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for batch in resync_kind(kind, event.resource_config):
        yield batch


@ocean.on_incremental_resync()
async def incremental_resync(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for batch in incremental_resync_kind(kind, event.resource_config):
        yield batch


register_live_events()
```

```python
# <pkg>/core/resync.py
async def resync_kind(kind: str, resource_config: ResourceConfig) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = resolve_spec(kind)                    # registry -> FALLBACK_SPEC
    if spec is None:
        logger.warning(f"Unsupported kind {kind}, skipping")
        return
    ...                                          # enabled_when, client, build_options, exporter (steps above)


async def incremental_resync_kind(kind, resource_config) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = resolve_spec(kind)
    if spec is None or not spec.incremental:
        return                                   # full-resync-only kind: nothing to do incrementally
    ...                                          # same steps as resync_kind; the exporter applies its own strategy
```

Notes:
- **Shared logic** lives in `resync_kind(kind, resource_config)` and `incremental_resync_kind(kind, resource_config)`: resolve the spec, check `enabled_when`, get the client for `client_type`, call `build_options`, and run the exporter.
- **Live events** are registered by `register_live_events()` in a loop over `spec.live_events`, never as one decorator per event.
- **Types** `ASYNC_GENERATOR_RESYNC_TYPE` and `RAW_ITEM` come from `port_ocean/core/ocean_types.py`.

## Enrichment

Enrichers live in `<pkg>/core/exporters/<kind>/enrichers.py`. The exporter declares which ones it supports in an `enrichers` dict, and the user picks from them through the selector.

```python
# <pkg>/core/exporters/abstract_enricher.py
class AbstractEnricher(ABC, Generic[ClientT]):
    namespaced: ClassVar[bool] = True                     # True: fields we define, merged under item["__<name>"]; False: vendor fields, merged as-is

    def __init__(self, client: ClientT) -> None:
        self.client = client

    @abstractmethod
    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]: ...
    # batch-level (one call per batch when the API allows). Returns the NEW fields only, same length and order as `items`
    # ({} for an item with nothing to add). It never mutates or returns the items themselves.


# <pkg>/core/exporters/abstract_exporter.py
class BaseOptions(BaseModel):
    enrichments: list[str] = []                           # names from the exporter's `enrichers`, taken from the selector


class AbstractExporter(ABC, Generic[ClientT]):
    enrichers: ClassVar[dict[str, type[AbstractEnricher]]] = {}    # name -> enricher; the name is what the user lists in the selector

    async def get_resource(self, options) -> RAW_ITEM:
        item = await self._get_resource(options)
        return (await self._enrich([item], options.enrichments))[0]

    async def get_resources(self, options) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for batch in self._get_resources(options):
            yield await self._enrich(batch, options.enrichments)

    async def _enrich(self, batch, names) -> list[RAW_ITEM]:
        # 1. instantiate the selected enrichers with self.client
        # 2. run them concurrently (asyncio.gather over this small, static set)
        # 3. isolate failures: an enricher that raises is logged and skipped, the batch and the other enrichers continue
        # 4. merge each enricher's fields into its item by position: under `__<name>` when `namespaced` (data we define),
        #    as-is when not (vendor fields)

    @abstractmethod
    async def _get_resource(self, options) -> RAW_ITEM: ...                      # base fetch only, no enrichment
    @abstractmethod
    def _get_resources(self, options) -> ASYNC_GENERATOR_RESYNC_TYPE: ...        # base fetch only, no enrichment

Note: use RAW_ITEM or dedicated modal

# <pkg>/core/exporters/repository/enrichers.py
class TeamsEnricher(AbstractEnricher[AcmeClient]):
    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]: ...    # [{"teams": [...]}, ...], merged as item["__teams"]


# <pkg>/core/exporters/repository/exporter.py
class RepositoryExporter(AbstractExporter[AcmeClient]):
    enrichers = {"teams": TeamsEnricher, "custom-properties": CustomPropertiesEnricher}


# <pkg>/config/selectors.py: the list is typed from the enricher names, so typos fail validation
class AcmeRepositorySelector(Selector):
    enrichments: list[Literal["teams", "custom-properties"]] = Field(
        default_factory=list,
        description="Optional enrichments. Each adds API calls per batch.",
    )
```

Rules:
- **Off by default.** Nothing runs unless it is listed in `enrichments`, and anything that adds a call per item must be opt-in. An always-needed completion of the vendor's own resource (a "get details" call) is not an enricher. It belongs in the exporter's base fetch.
- **Concurrency is managed, not hand-written.** `_enrich()` runs the selected enrichers concurrently. Inside `enrich()`, per-item calls are bounded with core's `semaphore_async_iterator` or `process_in_queue`. Never use an unbounded `asyncio.gather` over items.
- **Independent enrichers.** Because they run concurrently and each returns only its own fields, an enricher can't read another's output. If one needs it, make it a single enricher.
- **Isolated failures.** `_enrich()` catches them: a failing enricher logs and leaves that field un-enriched. It never drops the item or fails the batch. A permission error such as 403 logs the missing scope.
- **Webhook parity.** `get_resource(options)` goes through the same `_enrich()`, so live-event entities match resync entities.
- **Probe.** An enricher that needs extra scopes declares them, and the kind's `probe_permissions` includes them when the enricher is enabled.
- **Cross-kind enrichments** used by several kinds go in `<pkg>/enrichments/<feature>/`, not in one kind's `enrichers.py`. Example: `included_files` in github, gitlab-v2 and azure-devops (`<pkg>/enrichments/included_files/`).
