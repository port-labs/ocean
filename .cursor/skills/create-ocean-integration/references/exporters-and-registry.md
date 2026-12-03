# Exporters and the kind registry

This page covers how a kind gets from `main.py` to the vendor API: `kinds.py`, then the registry, then the exporter, then the client. The folder layout, the full `KindSpec` fields, the resync engine and enrichers are defined in [structure.md](structure.md). This page shows how to build them.

## Flow

```
main.py  @ocean.on_resync()  ──►  core/resync.py  resync_kind(kind, resource_config)
                                        │  1. resolve KindSpec (registry → FALLBACK_SPEC)
                                        │  2. check enabled_when
                                        │  3. client (per `client_type`) from client_factory, options from build_options
                                        ▼
                                  <Kind>Exporter(client).get_resources(options)
                                        │  endpoint constants, params, enrichers
                                        ▼
                                  client.send_paginated_request(ENDPOINT, ...)
```

`main.py` never changes when you add a kind. Adding a kind is a new exporter folder plus one registry entry.

## Kinds

Every kind is defined once, in `<pkg>/kinds.py`:

```python
from enum import StrEnum


class ObjectKind(StrEnum):
    PROJECT = "project"
    ISSUE = "issue"
    SCAN_RESULT = "scan-result"
```

- Values are kebab-case and singular, and match the vendor's terms where that makes sense.
- Pick kinds that add catalog value: services, infrastructure, security findings, ownership and teams, and the parents they hang off.
- Resource configs use `kind: Literal[ObjectKind.X]` (see [port-config.md](port-config.md#selectors-and-resource-configs)).

## Abstract exporter and enrichers

The base classes (`AbstractExporter`, `AbstractEnricher`, `BaseOptions`) and the enrichment rules are defined in [structure.md](structure.md#enrichment). Exporters implement `_get_resource` and `_get_resources` (base fetch only). The base class's public `get_resource` / `get_resources` run the enrichers the user selected, so exporters never call enrichers themselves.

```python
# <pkg>/core/exporters/abstract_exporter.py  (shape; full version in structure.md)
class BaseOptions(BaseModel):
    enrichments: list[str] = []          # names from the exporter's `enrichers`, taken from the selector


class AbstractExporter(ABC, Generic[ClientT]):
    enrichers: ClassVar[dict[str, type[AbstractEnricher]]] = {}

    def __init__(self, client: ClientT) -> None:
        self.client = client             # received, never built here

    async def get_resource(self, options) -> RAW_ITEM: ...      # _get_resource + _enrich
    async def get_resources(self, options) -> ASYNC_GENERATOR_RESYNC_TYPE: ...   # _get_resources + _enrich per batch

    @abstractmethod
    async def _get_resource(self, options) -> RAW_ITEM: ...
    @abstractmethod
    def _get_resources(self, options) -> ASYNC_GENERATOR_RESYNC_TYPE: ...
```

## One folder per kind

```
<pkg>/core/exporters/project/
├── __init__.py       # from .exporter import ProjectExporter; from .options import ...
├── exporter.py
├── options.py
├── models.py         # optional
├── queries.py        # optional (GraphQL / JQL / ...)
├── enrichers.py      # optional
└── live_events.py    # optional
```

### options.py

Typed options keep exporters independent of the selector models. `build_options` in the registry converts a resource config into these options. Options extend `BaseOptions` so `enrichments` reaches the base exporter.

```python
from <pkg>.core.exporters.abstract_exporter import BaseOptions


class SingleProjectOptions(BaseOptions):
    project_id: str


class ListProjectOptions(BaseOptions):
    include_archived: bool = False
```

### exporter.py

```python
from <pkg>.clients.http.acme_client import AcmeClient
from <pkg>.core.exporters.abstract_exporter import AbstractExporter
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from .enrichers import MembersEnricher
from .options import ListProjectOptions, SingleProjectOptions

PROJECTS_ENDPOINT = "projects"
PROJECT_ENDPOINT = "projects/{project_id}"


class ProjectExporter(AbstractExporter[AcmeClient]):
    enrichers = {"members": MembersEnricher}     # opt-in; names match the selector's Literal

    async def _get_resource(self, options: SingleProjectOptions) -> RAW_ITEM:
        return await self.client.send_api_request(
            PROJECT_ENDPOINT.format(project_id=options.project_id)
        )

    async def _get_resources(self, options: ListProjectOptions) -> ASYNC_GENERATOR_RESYNC_TYPE:
        params = {"archived": str(options.include_archived).lower()}
        async for batch in self.client.send_paginated_request(PROJECTS_ENDPOINT, params=params):
            yield batch
```

Rules:
- Endpoint paths are module constants in the kind's `exporter.py`. Query templates go in that kind's `queries.py`.
- Yield `RAW_ITEM` dicts with vendor field names, so mappings match the vendor docs and `.port/examples`. If you validate with `models.py`, yield `model.dict(by_alias=True)`.
- Yield each page as soon as it arrives. Don't collect everything into a list first.
- Enrichment lives in `enrichers.py` and is off unless listed in the selector's `enrichments`. `get_resource` goes through the same `_enrich()` as `get_resources`, so live-event entities match resync entities.

### Child kinds

A child kind (for example issues per project) iterates its parent inside its own exporter. Don't make the engine nest kinds.

```python
class IssueExporter(AbstractExporter[AcmeClient]):
    async def get_resources(self, options: ListIssueOptions):
        async for projects in ProjectExporter(self.client).get_resources(ListProjectOptions()):
            tasks = [self._issues_for(project) for project in projects]
            async for issues in stream_async_iterators_tasks(*tasks):
                yield issues
```

- Bound the fan-out with core helpers: `stream_async_iterators_tasks` or `semaphore_async_iterator` from `port_ocean/utils/async_iterators.py`. Never use an unbounded `asyncio.gather` over items.
- When parents are expensive to list and several kinds need them, cache the parent iterator with `@cache_iterator_result()` (`port_ocean/utils/cache.py`).
- Put the parent's id or key on each child item (for example `item["__project"] = {"id": ...}`) so the mapping can build the relation.

## Registry entry

The `KindSpec` fields and engine steps are defined in [structure.md](structure.md#kind-registry). One entry per kind:

```python
# <pkg>/core/registry.py
from <pkg>.config.resources import AcmeProjectResourceConfig, AcmeIssueResourceConfig
from <pkg>.core.exporters.project import ProjectExporter, ListProjectOptions
from <pkg>.core.exporters.issue import IssueExporter, ListIssueOptions
from <pkg>.core.exporters.issue.live_events import ISSUE_LIVE_EVENTS


def _project_options(config: AcmeProjectResourceConfig) -> ListProjectOptions:
    return ListProjectOptions(
        include_archived=config.selector.include_archived,
        include=config.selector.include,
    )


KIND_REGISTRY: dict[ObjectKind, KindSpec] = {
    ObjectKind.PROJECT: KindSpec(exporter=ProjectExporter, build_options=_project_options),
    ObjectKind.ISSUE: KindSpec(
        exporter=IssueExporter,
        build_options=lambda c: ListIssueOptions(state=c.selector.state),
        incremental=True,
        live_events=ISSUE_LIVE_EVENTS,
    ),
}
```

- `build_options` is the only place that reads the selector. Exporters only see options.
- Set `client_type` only when the kind needs a non-HTTP client (GraphQL, SDK).
- Set `incremental=True` only when the exporter applies an incremental strategy (see [structure.md](structure.md#kind-registry)).
- Use `enabled_when` and `FALLBACK_SPEC` instead of extra handlers or early returns in `main.py`.

## main.py

`main.py` only wires things up. Copy the shape from [structure.md](structure.md#dispatch): one `@ocean.on_resync()`, one `@ocean.on_incremental_resync()`, `register_live_events()`, and `@ocean.on_start()` when needed. It never contains business logic, endpoint paths, client construction or a decorator per kind.

## Adding a kind

1. Add the member to `ObjectKind` in `kinds.py`.
2. Create `core/exporters/<kind>/` with `exporter.py`, `options.py` and `__init__.py`.
3. Add the selector and resource config in `config/` ([port-config.md](port-config.md)).
4. Add the `KIND_REGISTRY` entry.
5. Add the blueprint, the mapping, `.port/examples/<kind>/a.json` and the kind in `spec.json` features ([port-config.md](port-config.md)).
6. Add `tests/<pkg>/core/exporters/<kind>/test_exporter.py` ([testing.md](testing.md)).

## Checklist

- [ ] Every kind is in `kinds.py`. There are no string literals for kinds elsewhere.
- [ ] There is one exporter folder per kind, and endpoint constants live in its `exporter.py`
- [ ] Exporters take a client and call only its generic methods
- [ ] `_get_resource` and `_get_resources` are implemented, options extend `BaseOptions`, and enrichers are opt-in via the selector
- [ ] Child fan-out is bounded by core helpers, and expensive parents are cached
- [ ] Every kind has a `KIND_REGISTRY` entry, and `main.py` has no per-kind handlers
