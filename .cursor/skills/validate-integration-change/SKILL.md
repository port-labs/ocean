---
name: validate-integration-change
description: Validate an Ocean integration with mock-backed scenarios against Port, and bootstrap validation/ when missing. Regression checks capture baseline on pre-change code with --update-expected then compare on the branch without the flag; other work uses hand-written validation/expected before running. Requires integrations/<name>/. See references/unsupported-integrations.md if unsupported.
---

# Validate Integration Change

Mock-backed scenarios, real Port org, report pass/fail and entity diffs. No `validation/` yet →
[bootstrap](references/bootstrapping-validation.md) first.

| Topic | Reference |
| --- | --- |
| Run mock + runner | [running-validation.md](references/running-validation.md) |
| Hand-write snapshots | [expected-entities.md](references/expected-entities.md) |
| Mock routes | [vendor-route-checklist.md](references/vendor-route-checklist.md) |

## Expectations and `--update-expected`

| Developer intent | `validation/expected/` | Runs |
| --- | --- | --- |
| **Regression check** (no behavior change) | Committed snapshots, **or** capture on **pre-change** revision | (1) `--update-expected` on base if baselines missing (2) **no flag** on their branch — compare only |
| **Everything else** (bootstrap, validate a change, mapping/blueprint work, vendor contract) | Agent **hand-writes** JSON from mocks + mapping + client logic **before** compare | **No flag** |

Rules: never `--update-expected` on the PR compare run; never to hide 4xx / 0 entities / mapping bugs. If `expected/` is empty, do not treat runner auto-seed as validation—hand-write or capture baseline on pre-change first.

**Regression flow:** baseline (repo or step 1) → compare on branch → re-baseline with flag or hand-edit only if they explicitly ask after an intentional diff.

## Modes (per kind)

Declare in step 1. A PR can mix modes. Hand-write details: [expected-entities.md](references/expected-entities.md).

| Mode | Typical diff signal | Snapshots |
| --- | --- | --- |
| **Intended** | Mapping, blueprints, new kinds | Hand-write affected fields before run |
| **Regression** | Client, auth, pagination, refactors | Frozen; use regression table above |
| **Vendor contract** | Mocks enforce API rules | Hand-write success path; unfixed client may fail — do not loosen mocks |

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

From `git diff`, pick scenarios and per-kind modes. Broad change or fresh bootstrap → run all scenarios.

### 2. Vendor docs + mocks

When routes or client HTTP behavior changed: [vendor-route-checklist.md](references/vendor-route-checklist.md).

### 3. Preflight

Tooling: repo `.venv/` and integration venv. Expectations per [Expectations and `--update-expected`](#expectations-and---update-expected). Happy-path client calls match doc-correct routes on the current branch.

### 4. Write expected (when not regression-only)

Per [expected-entities.md](references/expected-entities.md). Skip file edits when baselines already exist or will be captured on pre-change code only.

### 5. Run

[running-validation.md](references/running-validation.md). Flag usage per [Expectations and `--update-expected`](#expectations-and---update-expected).

### 6. Report

| Outcome | Action |
| --- | --- |
| `status: error` | Show `error`; stop |
| `matched` (regression compare) | No entity regression |
| `different` (regression) | Explain `entity_diff`; don't overwrite |
| `different` (hand-written expected) | Fix prediction or report integration bug |
| Vendor contract + 4xx / 0 entities on unfixed client | Expected FAIL |
| Compare with empty `expected/` and false `matched` | Invalid run — fix expectations, rerun |

### 7. Summarize

Per scenario pass/fail; modes; what was hand-written or where baseline came from; Port leftovers if any.
