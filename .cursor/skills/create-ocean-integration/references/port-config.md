# Port configuration

This page covers everything Port provisions or reads for the integration: `.port/spec.json`, the selectors and resource configs in `<pkg>/config/`, blueprints, the default mapping and `.port/examples`.

```
integrations/<name>/.port/
├── spec.json                         # metadata, config fields, features (required)
├── resources/
│   ├── blueprints.json               # default blueprints, provisioned on install
│   └── port-app-config.yml           # default mapping, provisioned on install
└── examples/<kind>/a.json[, b.json]  # raw vendor payloads, published by the release workflow
```

There is no root `examples/` folder. The release workflow uploads `.port/examples/` next to `spec.json` (`.github/workflows/release-integrations.yml`).

## spec.json

```json
{
  "title": "Acme",
  "description": "Acme integration for Port Ocean",
  "icon": "Acme",
  "docs": "https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/<category>/<integration>",
  "recommendedInstallationMethod": "Saas",
  "formMappingEnabled": true,
  "testConnectionAvailable": true,
  "features": [
    {
      "type": "exporter",
      "section": "Code Quality & Security",
      "resources": [
        { "kind": "project" },
        { "kind": "issue" },
        { "kind": "scan-result" }
      ]
    }
  ],
  "configurations": [
    {
      "name": "acmeBaseUrl",
      "required": false,
      "type": "url",
      "default": "https://api.acme.com",
      "description": "Base URL of the Acme API. Change it for self-hosted Acme."
    },
    {
      "name": "acmeApiKey",
      "required": true,
      "type": "string",
      "sensitive": true,
      "description": "Acme API key with projects:read and issues:read scopes. See <link> to create one."
    },
    {
      "name": "acmeWebhookSecret",
      "required": false,
      "type": "string",
      "sensitive": true,
      "description": "Shared secret for verifying Acme webhook signatures. Required when live events are enabled."
    }
  ],
  "saas": {
    "enabled": true,
    "oauthConfiguration": {
      "requiredSecrets": [
        {
          "name": "acmeApiKey",
          "value": ".oauthData.accessToken",
          "description": "OAuth access token used as the Acme API credential."
        }
      ]
    },
    "liveEvents": {
      "enabled": true
    }
  },
  "actionsProcessingEnabled": true,
  "actions": [
    {
      "name": "create_issue",
      "icon": "Acme",
      "description": "Open a new issue on an Acme project.",
      "allowedExecutionIdentities": ["actor", "service_account"],
      "inputs": [
        {
          "name": "projectId",
          "title": "Project ID",
          "type": "string",
          "description": "Acme project identifier.",
          "required": true
        },
        {
          "name": "title",
          "title": "Title",
          "type": "string",
          "description": "Issue title.",
          "required": true
        }
      ]
    }
  ]
}
```

JSON can't hold comments, so the rules are listed here:
- `features[].resources` lists every kind in `kinds.py`, in the same order you want them to sync.
- `section` is the catalog category, for example `Code Quality & Security`, `Git Providers` or `Cloud`. Copy it from a similar integration.
- Configuration `name`s are camelCase and read as snake_case in code (`acmeApiKey` becomes `ocean.integration_config["acme_api_key"]`).
- Mark secrets as `"sensitive": true`. Each description should say which scopes the credential needs and link to how to create it.
- Set `formMappingEnabled` to `true` when default blueprints and mapping are provisioned from `.port/resources/`.
- Set `testConnectionAvailable` to `true` when a probe is implemented (`@ocean.on_probe`).
- Set `saas.liveEvents.enabled` to `true` only when webhooks are implemented; add a webhook secret (or equivalent) to `configurations` if the vendor signs payloads.
- Add `saas.oauthConfiguration` when Port OAuth installs should map tokens into integration secrets (see gitlab-v2).
- Set `actionsProcessingEnabled` to `true` and list `actions` when the integration registers `@ocean.on_action` handlers; action `name` must match the handler identifier. Input `name` values are camelCase in JSON and snake_case in Python. Omit `actions` / set `actionsProcessingEnabled` to `false` when there are no actions.

## Selectors and resource configs

Selectors give users control over how much data they sync. They live in `<pkg>/config/`.

```python
# <pkg>/config/selectors.py
from typing import Literal

from port_ocean.core.handlers.port_app_config.models import Selector
from pydantic.v1 import Field


class AcmeProjectSelector(Selector):
    include_archived: bool = Field(
        default=False,
        alias="includeArchived",
        description="Also sync archived projects. Increases data volume.",
    )
    enrichments: list[Literal["members"]] = Field(
        default_factory=list,
        description="Optional enrichments. Each adds API calls per batch.",
    )
```

```python
# <pkg>/config/resources.py
from typing import Literal

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from <pkg>.kinds import ObjectKind


class AcmeProjectResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.PROJECT]
    selector: AcmeProjectSelector
    probe_permissions = ...        # scopes this kind needs; see clients-and-auth.md
```

```python
# <pkg>/config/port_app_config.py
from port_ocean.core.handlers.port_app_config.models import PortAppConfig, ResourceConfig
from pydantic.v1 import Field


class AcmePortAppConfig(PortAppConfig):
    resources: list[AcmeProjectResourceConfig | AcmeIssueResourceConfig | ResourceConfig] = Field(
        default_factory=list
    )
```

`integration.py` stays thin: `AcmeIntegration(BaseIntegration)` with an `AppConfigHandlerClass` that points at `AcmePortAppConfig`.

Design rules:
- **Fast defaults.** Any flag that greatly increases data volume or adds a call per item defaults to `False` or empty.
- **camelCase in YAML.** Use `alias="includeArchived"` so the mapping reads naturally.
- **Typed enrichment lists.** Type `enrichments` with `Literal[...]` of the enricher names, so typos fail validation (see [structure.md](structure.md#enrichment)).
- Selectors are read only in the registry's `build_options` ([exporters-and-registry.md](exporters-and-registry.md#registry-entry)).

## Blueprints

`.port/resources/blueprints.json` defines the **default** blueprints Port provisions on install (see the tree above). Include an entry for each blueprint the default mapping targets—not necessarily one blueprint per kind in `spec.json`. Several kinds can share a blueprint.

### Property types

| Data | Type | Format / notes |
|---|---|---|
| Status or state | `string` | `enum` + `enumColors`: green for healthy/done, red for failing/critical, orange for high, yellow for pending/medium, blue for low, lightGray for inactive/unknown. Use the same palette for severity and priority. |
| URL | `string` | `format: "url"` |
| Date and time | `string` | `format: "date-time"` (ISO8601) |
| Long text (README, description) | `string` | `format: "markdown"` |
| Count | `number` | |
| List of strings | `array` | |
| Flag | `boolean` | |

### What to include

| Include by default | Leave out (offer through a selector or custom mapping) |
|---|---|
| Name, status, owner, link | Verbose text, raw configs |
| created and updated timestamps | Rarely used flags |
| Security fields (severity, counts) | Fields that need an extra call per item |
| Parent references | Anything that greatly increases data volume |

### Relations

Child-to-parent relations build the hierarchy. Use `many: true` for many-to-many relations such as teams.

```json
"relations": {
  "project": { "title": "Project", "target": "acmeProject", "required": false, "many": false },
  "teams":   { "title": "Teams",   "target": "acmeTeam",    "required": false, "many": true }
}
```

Keep relations `required: false`, so an entity isn't rejected when its parent is missing or filtered out.

### Identifiers

| Source | Mapping |
|---|---|
| Numeric ID | `.id \| tostring` |
| UUID or string ID | `.id` |
| Unique only within a parent | `.__project.id + "/" + (.id \| tostring)` |

Don't use names, URLs or any field that can change.

### Example

```json
{
  "identifier": "acmeFinding",
  "title": "Acme Finding",
  "icon": "Alert",
  "schema": {
    "properties": {
      "severity": {
        "type": "string",
        "title": "Severity",
        "enum": ["critical", "high", "medium", "low", "info"],
        "enumColors": { "critical": "red", "high": "orange", "medium": "yellow", "low": "blue", "info": "lightGray" }
      },
      "status": {
        "type": "string",
        "title": "Status",
        "enum": ["open", "resolved", "suppressed"],
        "enumColors": { "open": "red", "resolved": "green", "suppressed": "lightGray" }
      },
      "link": { "type": "string", "format": "url", "title": "Link" },
      "detectedAt": { "type": "string", "format": "date-time", "title": "Detected At" }
    },
    "required": []
  },
  "relations": {
    "project": { "title": "Project", "target": "acmeProject", "required": false, "many": false }
  }
}
```

## Mappings

`.port/resources/port-app-config.yml` is the **default** mapping Port provisions on install. It need not list every kind in `spec.json`—only those you ship out of the box.

```yaml
deleteDependentEntities: true
createMissingRelatedEntities: true
resources:
  - kind: project
    selector:
      query: 'true'
      includeArchived: false
    port:
      entity:
        mappings:
          identifier: .id | tostring
          title: .name
          blueprint: '"acmeProject"'
          properties:
            url: .web_url
            status: .state
            createdAt: .created_at
  - kind: finding
    selector:
      query: 'true'
    port:
      entity:
        mappings:
          identifier: .id
          title: .title
          blueprint: '"acmeFinding"'
          properties:
            severity: .severity | ascii_downcase
            status: .status
            link: .html_url
            detectedAt: .detected_at
          relations:
            project: .__project.id | tostring
```

Common JQ patterns:

| Need | JQ |
|---|---|
| Default for a missing field | `.description // ""` |
| Epoch ms to ISO | `.created_at / 1000 \| strftime("%Y-%m-%dT%H:%M:%SZ")` |
| Array of names | `[.labels[].name]` |
| Derived status | `if .merged_at then "merged" elif .closed_at then "closed" else "open" end` |
| Nested field | `.owner.login` |
| Enum normalisation | `.severity \| ascii_downcase` |

Every mapped field must exist in `.port/examples/<kind>/a.json`. Every enum value a mapping can produce must be in the blueprint's `enum`.

## Examples

`.port/examples/<kind>/a.json` holds a real (or docs-copied) vendor payload for one item, exactly as the exporter yields it, including any `__<name>` enrichment keys.

- Use one folder per kind, with the folder named after the kind value (kebab-case).
- Add `b.json` and so on for meaningfully different shapes, such as an archived item or a different type.
- Remove secrets, emails and internal hostnames.
- These payloads show the vendor shape in docs and for mapping authors. Unit tests and the [integration test harness](testing.md#integration-tests) can load them too.

## Checklist

- [ ] `spec.json` features list every kind, configs are camelCase, and secrets are `sensitive`
- [ ] `liveEvents.enabled` matches whether webhooks are implemented
- [ ] There is a selector and resource config per kind in `<pkg>/config/`, with fast defaults and documented cost
- [ ] Blueprints use stable identifiers, enums have `enumColors`, and relations are child-to-parent with `required: false`
- [ ] The mapping covers every kind, and every mapped field exists in `.port/examples/<kind>/a.json`
- [ ] There is no root `examples/` folder
