# Webhook Patterns

Snippets below omit the imports shown here and in the base processor section:

```python
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)
```

## Event-to-Kind Mapping

Map each webhook event type to the corresponding ObjectKind:

```python
# <pkg>/core/exporters/<kind>/live_events.py (one per kind; the registry collects them)
from enum import StrEnum

from <pkg>.kinds import ObjectKind


class EventType(StrEnum):
    PROJECT_CREATED = "project.created"
    PROJECT_UPDATED = "project.updated"
    PROJECT_DELETED = "project.deleted"
    ISSUE_CREATED = "issue.created"
    ISSUE_UPDATED = "issue.updated"
    RESOURCE_CREATED = "resource.created"
    RESOURCE_UPDATED = "resource.updated"

# Event to Kind mapping (ObjectKind is defined in <pkg>/kinds.py)
EVENT_KIND_MAP: dict[EventType, ObjectKind] = {
    EventType.PROJECT_CREATED: ObjectKind.PROJECT,
    EventType.PROJECT_UPDATED: ObjectKind.PROJECT,
    EventType.PROJECT_DELETED: ObjectKind.PROJECT,
    EventType.ISSUE_CREATED: ObjectKind.ISSUE,
    EventType.ISSUE_UPDATED: ObjectKind.ISSUE,
}

# Events that trigger deletion vs upsert
DELETE_EVENTS = {EventType.PROJECT_DELETED}
```

Use this mapping in webhook processors to route events correctly.

## Base Webhook Processor Structure

`WebhookEvent` has **no** `body` attribute. It exposes the parsed JSON as `event.payload`, the headers as `event.headers`, and the raw request through `event._original_request` (a `WebhookOriginalRequest` with an async `body()` method). Signature verification must run on the **raw bytes**, so read them with `await event._original_request.body()`. `_original_request` is also populated for events delivered through Redis (via `WebhookRequestAdapter`), but guard against `None` anyway.

`authenticate(payload, headers)` receives no raw body, so it cannot verify an HMAC. Do the verification in `should_process_event`, where the full event is available, and have `authenticate` return `True` only because that check already happened there.

```python
import hashlib
import hmac
from abc import abstractmethod

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
    WebhookProcessorType,
)
from port_ocean.core.handlers.webhook.webhook_event import (
    EventHeaders,
    EventPayload,
    WebhookEvent,
    WebhookOriginalRequest,
)


class AbstractServiceWebhookProcessor(AbstractWebhookProcessor):
    """Base processor with signature verification."""

    @classmethod
    def get_processor_type(cls) -> WebhookProcessorType:
        # WEBHOOK (the default) maps events to Port entities.
        # Use WebhookProcessorType.ACTION for processors that update action runs.
        return WebhookProcessorType.WEBHOOK

    async def authenticate(self, payload: EventPayload, headers: EventHeaders) -> bool:
        # No raw body here, so the HMAC check lives in should_process_event.
        return True

    async def should_process_event(self, event: WebhookEvent) -> bool:
        if not await self._should_process_event(event):
            return False
        if not event._original_request:
            logger.error("Webhook event is missing the original request")
            return False
        return await self._verify_signature(event._original_request)

    async def _verify_signature(self, request: WebhookOriginalRequest) -> bool:
        webhook_secret = ocean.integration_config.get("webhook_secret")
        if not webhook_secret:
            logger.warning(
                "No webhook_secret configured, skipping signature verification"
            )
            return True

        signature = request.headers.get("x-signature")
        if not signature:
            logger.warning("Missing signature header")
            return False

        body = await request.body()  # raw bytes, exactly as the provider signed them
        expected = hmac.new(
            webhook_secret.encode(), body, hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(signature, expected)

    @abstractmethod
    async def _should_process_event(self, event: WebhookEvent) -> bool:
        pass
```

Header names: request headers are lower-cased by Starlette, so use lower-case keys (`x-signature`). Always compare with `hmac.compare_digest`, never `==`.

## Payload Validation Strategy

**Rule: Validate exactly what `handle_event` will access directly.**

The `validate_payload` method serves as a contract: if it returns `True`, then `handle_event` can safely access those fields using direct indexing `[]` instead of `.get()`.

### How to Decide What to Validate

1. **Write `handle_event` first** (or outline it) to identify which payload fields you access
2. **Validate those exact fields** in `validate_payload`
3. **Use `[]` indexing** in `handle_event` for validated fields (not `.get()`)

### Example: Trace Validation to Usage

```python
class ProjectWebhookProcessor(AbstractServiceWebhookProcessor):

    async def validate_payload(self, payload: EventPayload) -> bool:
        # Validate ONLY fields that handle_event will access directly
        # Use .get() in validation to avoid KeyError on malformed payloads

        if not payload.get("event_type"):
            return False

        project = payload.get("project")
        if not isinstance(project, dict):
            return False
        if not project.get("id"):
            return False

        return True

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        # CORRECT: Use [] for validated fields - they are guaranteed to exist
        event_type = payload["event_type"]
        project_id = payload["project"]["id"]

        # WRONG: Don't use .get() for validated fields - it implies uncertainty
        # project_id = payload.get("project", {}).get("id")  # NO!

        if event_type == EventType.PROJECT_DELETED:
            return WebhookEventRawResults(
                updated_raw_results=[],
                deleted_raw_results=[{"id": project_id}],
            )

        # Fetch full resource data
        client = create_acme_client()   # from <pkg>/clients/client_factory.py
        exporter = ProjectExporter(client)
        project = await exporter.get_resource(SingleProjectOptions(project_id=project_id))

        return WebhookEventRawResults(
            updated_raw_results=[project] if project else [],
            deleted_raw_results=[],
        )
```

### Validation Patterns

| Payload Structure | Validation in validate_payload (use .get()) | Usage in handle_event (use []) |
|-------------------|---------------------------------------------|-------------------------------|
| `payload["id"]` | `payload.get("id")` | `payload["id"]` |
| `payload["project"]["id"]` | `payload.get("project", {}).get("id")` | `payload["project"]["id"]` |
| `payload["action"]` | `payload.get("action") in VALID_ACTIONS` | `payload["action"]` |
| Optional field | Don't validate | `payload.get("description")` |

### Anti-Pattern: Using .get() for Validated Fields

```python
# BAD: Implies the field might not exist, but we validated it
async def handle_event(self, payload, resource_config):
    project_id = payload.get("project", {}).get("id")  # Wrong!
    if not project_id:  # Defensive code that shouldn't be needed
        return WebhookEventRawResults([], [])

# GOOD: Direct access for validated fields
async def handle_event(self, payload, resource_config):
    project_id = payload["project"]["id"]  # Correct - validated in validate_payload
```

## Resource Webhook Processor

```python
class ResourceWebhookProcessor(AbstractServiceWebhookProcessor):
    events = [EventType.RESOURCE_CREATED, EventType.RESOURCE_UPDATED]

    async def _should_process_event(self, event: WebhookEvent) -> bool:
        event_type = event.payload.get("event_type")
        return event_type in [e.value for e in self.events]

    async def validate_payload(self, payload: EventPayload) -> bool:
        # Use .get() to safely check fields that handle_event will access
        resource = payload.get("resource")
        if not isinstance(resource, dict):
            return False
        if not resource.get("id"):
            return False
        return True

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.RESOURCE]

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        # Use [] indexing - fields were validated
        resource_id = payload["resource"]["id"]

        client = create_acme_client()   # from <pkg>/clients/client_factory.py
        exporter = ResourceExporter(client)

        resource = await exporter.get_resource(SingleResourceOptions(resource_id=resource_id))
        return WebhookEventRawResults(
            updated_raw_results=[resource] if resource else [],
            deleted_raw_results=[],
        )
```

## Webhook Registration

```python
# <pkg>/webhook/registry.py, called from main.py as register_live_events()
WEBHOOK_PATH = "/webhook"

def register_live_events() -> None:
    ocean.add_webhook_processor(WEBHOOK_PATH, ResourceWebhookProcessor)
    ocean.add_webhook_processor(WEBHOOK_PATH, AnotherResourceProcessor)
```

### Static paths only (required for Redis live events)

When live events are delivered through the Redis stream consumer (`live_events.type: redis`), Ocean routes each message to processors by **exact path match**. The stream's `webhookPath` field is normalized (for example `integration/webhook` → `/webhook`) and compared against the paths registered via `ocean.add_webhook_processor()` — see `RedisStreamConsumer._handle_message` in `port_ocean/consumers/redis_stream_consumer.py`.

**Do not register dynamic FastAPI route patterns** such as `/webhook/{run_id}`. FastAPI may accept direct HTTP POSTs to `/webhook/run_1`, but Redis live events arrive with `webhookPath` set to the concrete request path (`/webhook/run_1`). That path will not match a registered template like `/webhook/{run_id}`, so the consumer logs *"No processors registered for webhookPath, acknowledging"* and **drops the event**.

| Registration | Direct HTTP POST | Redis live events |
|--------------|------------------|-------------------|
| `/webhook` | ✅ | ✅ |
| `/webhook/monitor-events` | ✅ | ✅ |
| `/webhook/{run_id}` | ✅ (FastAPI path param) | ❌ dropped |

**Use static paths only.** Examples:

- **Single endpoint** — register `/webhook` and filter event types in `should_process_event()`
- **Multiple static endpoints** — e.g. `/webhook` and `/webhook/monitor-events` (Datadog pattern)

**Correlate per-request context** from the payload, headers, or query string—not from URL path templates. If a third party needs a unique callback URL per subscription, point every callback at the same static integration path.

```python
# WRONG for Redis live events — dynamic path template
ocean.add_webhook_processor("/webhook/{run_id}", MyProcessor)

# CORRECT — static path; extract correlation ids in the processor
ocean.add_webhook_processor("/webhook", MyProcessor)
```

## Verification Patterns by Provider

| Provider | Header | Format | Algorithm |
|----------|--------|--------|-----------|
| GitHub | `x-hub-signature-256` | `sha256=<hex>` (strip prefix or compare with it) | HMAC-SHA256 over the raw body |
| Okta | `Authorization` | Custom token | String match |
| Generic | `x-signature` | Hex digest | HMAC-SHA256 over the raw body |

## Webhook Challenge Verification

Some providers (Okta, Slack) verify webhook URLs with a challenge:

```python
# integration.py
class CustomLiveEventsProcessorManager(LiveEventsProcessorManager):
    def _register_route(self, path: str) -> None:
        @ocean.app.router.api_route(path, methods=["GET", "POST"])
        async def handle_webhook(request: Request):
            if request.method == "GET":
                # Handle verification challenge
                challenge = request.headers.get("x-verification-challenge")
                if challenge:
                    return {"verification": challenge}

            # Normal POST handling
            event = await WebhookEvent.from_request(request)
            await self._event_queues[path].put(event)
            return {"status": "ok"}
```
