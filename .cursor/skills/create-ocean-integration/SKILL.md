---
name: create-ocean-integration
description: |
  Build new Ocean integrations that sync third-party API data into Port's software catalog.
  Use when asked to create an integration, add a new data source, build a connector,
  or sync external API data into Port catalog.

  Required argument: integration name (e.g., "Jira", "Datadog", "PagerDuty")
  Optional arguments: task_id (branch name), API base URL, auth type (bearer/api-key/oauth),
  resources to sync, webhook support (yes/no)
---

# Create Ocean Integration

Build production-ready Ocean integrations that sync third-party API data into Port's software catalog.

## Getting Started

When invoking this skill, provide:

**Required:**
- `integration name` - The third-party service to integrate (e.g., "Jira", "Datadog", "PagerDuty")

**Optional (provide if known):**
- `task_id` - Branch name for the work (e.g., "PORT-1234", "feature/datadog-integration", "task_wer3rf3r")
- `API base URL` - The API endpoint (e.g., "https://api.service.com/v1")
- `Auth type` - Authentication method: bearer, api-key, oauth2
- `Resources to sync` - Specific entities to sync (e.g., "projects, issues, users")
- `Webhook support` - Whether to implement live events (yes/no)

**Example invocations:**
- "Create an integration for Datadog"
- "Build a PagerDuty integration with OAuth2 auth, syncing services and incidents"
- "Create a Snyk integration with API key auth at https://api.snyk.io/v1"

## Execution Boundaries

### What You CAN Do Freely (No Approval Needed)

| Action | Examples | Notes |
|--------|----------|-------|
| **Search the web** | Search for API docs, rate limit info, auth methods | Always allowed for evidence gathering |
| **Read third-party docs** | Fetch API reference pages, developer guides | Essential for verification |
| **Read codebase files** | Read, Grep, Glob on existing integrations | Always allowed |
| **Create/modify files** | Write integration code, configs, tests | Within `integrations/{name}/` only |
| **Run lint/format** | `make lint`, `make format`, `black`, `isort`, `ruff` | On created integration only |
| **Auto-fix lint errors** | `black .`, `isort .`, `ruff --fix` | On `integrations/{name}/` only |
| **Run tests** | `make test` on the integration | Always allowed |
| **Create feature branch** | `git checkout -b {task_id}` or `feature/{integration}` | Use task_id if provided, else feature/{integration} |
| **Commit changes** | `git commit` to feature branch | Never to main |

### What Requires Approval (Ask First)

| Action | Why | How to Ask |
|--------|-----|------------|
| **Push to remote** | Could affect CI/CD, others' work | "Ready to push. Should I push to origin?" |
| **Create PR** | Requires review process | "Implementation complete. Should I create a PR?" |
| **Modify shared code** | Could break other integrations | "This requires changing `port_ocean/...`. Proceed?" |
| **Add new dependencies** | Affects package size, security | "Need to add `aiolimiter`. Approve adding dependency?" |
| **Run integration locally** | May require credentials, env setup | "Ready to test locally. Do you have credentials configured?" |
| **Delete files/branches** | Could lose work | "Should I delete the old implementation?" |

### What You CANNOT Do (Forbidden)

| Action | Why |
|--------|-----|
| Push to main/master | Could break production |
| Force push | Could lose work |
| Commit secrets/credentials | Security risk |
| Modify `.env` files | Contains secrets |
| Run against production APIs without permission | Could affect data |

If a task requires a forbidden action, **STOP** and report:

```
BLOCKED: This requires {action} which is not allowed.
Please {alternative approach}.
```

## Reference docs

Load only the reference the current step needs.

| Reference | Load when you are... |
|---|---|
| [structure.md](references/structure.md) | Laying out files, or checking any structural rule (kinds, registry, dispatch, enrichers, naming). This is the source of truth. |
| [api-evidence.md](references/api-evidence.md) | Researching the vendor API before writing code (template for auth, pagination, rate limits, scopes) |
| [clients-and-auth.md](references/clients-and-auth.md) | Writing the base client, client factory or authenticators, or handling errors and 403s |
| [exporters-and-registry.md](references/exporters-and-registry.md) | Writing exporters, options, the `KIND_REGISTRY` entries or `main.py` |
| [pagination-patterns.md](references/pagination-patterns.md) | Implementing `send_paginated_request` |
| [rate-limiting-patterns.md](references/rate-limiting-patterns.md) | Adding rate or concurrency limits |
| [webhook-patterns.md](references/webhook-patterns.md) | Adding live events (only if the vendor supports webhooks) |
| [port-config.md](references/port-config.md) | Writing `spec.json`, selectors, resource configs, blueprints, mappings or `.port/examples` |
| [testing.md](references/testing.md) | Writing `tests/<pkg>/` unit tests or the `integration_tests/` harness |

## Data flow

```
Vendor API ──► client (auth, paging, rate limits, errors)
           ──► exporter per kind (endpoints, options, enrichers)
           ──► core/resync.py via KIND_REGISTRY ◄── main.py (one @ocean.on_resync())
           ──► Ocean applies the JQ mapping ──► Port catalog
```

When debugging, follow the data along this path. Does the API return data? Does the client parse it? Does the exporter yield it? Is the kind registered? Is the mapping correct?

## Workflow

### 1. Gather API evidence

Don't assume anything about the vendor API. Verify it from the official docs and fill in the template in [api-evidence.md](references/api-evidence.md), with a source link for every entry. Share it with the user, and ask about anything marked `UNKNOWN`.

### 2. Choose the kinds

List the vendor entities that add catalog value (services, infrastructure, security findings, ownership and teams) and their parent-child hierarchy. Each kind becomes an `ObjectKind` member in `<pkg>/kinds.py`, with a singular, kebab-case value. See [exporters-and-registry.md](references/exporters-and-registry.md#kinds).

Write down any non-obvious decisions (for example, "cursor pagination, so cache projects because of a 100 req/min limit") with the rationale and the trade-offs you accepted, so they can go in the PR description.

### 3. Bootstrap with `make new`

Always start from the scaffold. `make new` is interactive and asks for Port credentials, so **ask the user to run it**:

```
ACTION REQUIRED: Please run `make new` in the ocean repo root.

Suggested inputs:
1. integration_name: {name}               (kebab-case)
2. integration_slug: {name}
3. integration_short_description: {Name} integration for Port Ocean
4. full_name / 5. email: {yours}
6. release_date: {Enter for today}
7. is_private_integration: n
8. port_client_id / 9. port_client_secret: {your Port credentials}
10. is_us_region: n (or y)

Then: cd integrations/{name} && make install && . .venv/bin/activate
Let me know when it's done.
```

Then reshape the scaffold into the layout in [structure.md](references/structure.md).

### 4. Implement

Work in this order, loading each reference as you reach it:

1. **Client and auth**: [clients-and-auth.md](references/clients-and-auth.md), [pagination-patterns.md](references/pagination-patterns.md), [rate-limiting-patterns.md](references/rate-limiting-patterns.md)
2. **Exporters, registry and `main.py`**: [exporters-and-registry.md](references/exporters-and-registry.md)
3. **Port configuration**: [port-config.md](references/port-config.md)
4. **Webhooks** (if supported): [webhook-patterns.md](references/webhook-patterns.md)
5. **Tests**: [testing.md](references/testing.md)

The non-negotiables, all detailed in the references:
- Clients are transport-generic. They have **no** `get_<resource>()` methods.
- There is one exporter folder per kind, and exporters receive their client from `client_factory.py`.
- `main.py` has one `@ocean.on_resync()` and one `@ocean.on_incremental_resync()` that delegate to the registry. It never has a decorator per kind.
- Defaults are fast. Anything costly sits behind a selector flag that defaults to off.
- A 403 produces an actionable message (endpoint, missing scope, docs link) and fails only that kind.
- Reuse core helpers instead of copying them (see the "Reuse core" rule in [structure.md](references/structure.md#rules)).
- Every change adds an intent file at `.ocean-release/<unique-name>.yaml`.

### 5. Plan the docs

Open a docs PR in `port-docs` alongside the integration PR. It should cover:
1. **Prerequisites**: least-privilege scopes per kind, and how to get credentials
2. **Configuration**: each `spec.json` field, with examples and which fields are sensitive
3. **Supported resources**: each kind, its default blueprint, and selector options with their cost
4. **Webhooks** (if supported): setup, supported events, signature verification
5. **Troubleshooting**: permission errors and rate limits

## Quality checklist

Before finalizing, run through each reference's checklist:

- [ ] `KNOWLEDGE.md` is filled per [api-evidence.md](references/api-evidence.md); every API fact in code traces to it, and nothing is assumed
- [ ] The layout and rules match [structure.md](references/structure.md)
- [ ] [clients-and-auth.md](references/clients-and-auth.md#checklist)
- [ ] [exporters-and-registry.md](references/exporters-and-registry.md#checklist)
- [ ] [port-config.md](references/port-config.md#checklist)
- [ ] [testing.md](references/testing.md#checklist)
- [ ] Webhooks (if any): static paths, real signature verification, and `validate_payload` matches what `handle_event` reads ([webhook-patterns.md](references/webhook-patterns.md))
- [ ] `make lint` and `make test` pass
- [ ] A docs PR is planned or opened in `port-docs`

## Gold-standard integrations to read

| Integration | Read it for |
|---|---|
| aws-v3 | Single `@ocean.on_resync()` dispatch, fallback exporter for custom kinds |
| github | Multiple auth strategies (PAT, GitHub App), REST and GraphQL clients, header-based rate limiter, `integration_tests/` harness, cross-kind enrichments |
| okta | Webhook verification challenge, user enrichment with nested pagination |
| checkmarx-one | OAuth token caching, several pagination styles, parent scan to child results |
| armorcode | A minimal integration: 3 kinds, no webhooks, simple client hierarchy |
| factory-ai | Committed `KNOWLEDGE.md`: vendor API facts, kind notes, and actions |
