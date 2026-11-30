---
name: validate-integration-change
description: Validate an Ocean integration with mock-backed scenarios against Port, and bootstrap validation/ when missing. Expectations, modes, snapshots, and report interpretation — references/expected-entities.md. Requires integrations/<name>/. See references/unsupported-integrations.md if unsupported.
---

# Validate Integration Change

Mock-backed scenarios, real Port org, report pass/fail and entity diffs. No `validation/` yet →
[bootstrap](references/bootstrapping-validation.md) first.

| Topic | Reference |
| --- | --- |
| Expectations, modes, snapshots, report | [expected-entities.md](references/expected-entities.md) |
| Run mock + runner | [running-validation.md](references/running-validation.md) |
| Mock routes | [vendor-route-checklist.md](references/vendor-route-checklist.md) |

## Boundaries

| Do | Don't |
| --- | --- |
| Docs first, then client; [vendor-route-checklist](references/vendor-route-checklist.md) | Permissive mock routes to green an unfixed client |
| Write `validation/` fixtures; `verified: false` on new routes | Change integration code to pass validation without saying why |
| One scenario run per request unless they ask to retry | Rerun to work around 4xx or DSP flakiness |
| Use report `error` for setup failures | Expose Port/vendor secrets from `.env` or logs |
| Stop if [unsupported](references/unsupported-integrations.md) | Run mock for unsupported integrations |

## Steps

### 1. Scope

Integration under `integrations/<name>/`. Missing `validation/scenarios.yaml` or `validation/mock/` → [bootstrapping-validation.md](references/bootstrapping-validation.md).

From `git diff`, pick scenarios and per-kind modes ([expected-entities.md](references/expected-entities.md) *Modes*). Broad change or fresh bootstrap → run all scenarios.

### 2. Vendor docs + mocks

When routes or client HTTP behavior changed: [vendor-route-checklist.md](references/vendor-route-checklist.md).

### 3. Preflight

Tooling: repo `.venv/` and integration venv ([running-validation.md](references/running-validation.md) *Prerequisites*). Expectations and modes: [expected-entities.md](references/expected-entities.md). Happy-path client calls match doc-correct routes on the current branch.

### 4. Write expected (when not regression-only)

[expected-entities.md](references/expected-entities.md) *Hand-write JSON*.

### 5. Run

[running-validation.md](references/running-validation.md).

### 6. Report

[expected-entities.md](references/expected-entities.md) *Report outcomes*.

### 7. Summarize

Per scenario pass/fail; modes; what was hand-written or where baseline came from; Port leftovers if any.
