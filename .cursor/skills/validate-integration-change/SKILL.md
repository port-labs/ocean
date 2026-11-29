---
name: validate-integration-change
description: Validate an Ocean integration with mock-backed scenarios against Port, and create those scenarios when they don't exist yet (validation/ folder with response models, mock routes, scenarios.yaml and expected entities). Use when the developer asks to validate, verify, trust local runs, regression-check, or check an integration change, or to add validation fixtures. Regression checks use --update-expected on the pre-change baseline then compare without the flag on their branch; all other cases use hand-written validation/expected before running. Requires the integration name (folder under integrations/). Stop first if unsupported—see references/unsupported-integrations.md.
---

# Validate Integration Change

Run an integration's validation scenarios against the mock vendor API and a real Port
org, then tell the developer what changed and what to do about it. If the integration has
no validation yet, build it first.

Running the scenarios is described in
[references/running-validation.md](references/running-validation.md). Read it first.
Building `validation/` from scratch is described in
[references/bootstrapping-validation.md](references/bootstrapping-validation.md). When to
write expected entities and when to leave them frozen is in
[references/expected-entities.md](references/expected-entities.md).
Mock routes must follow vendor docs first:
[references/vendor-route-checklist.md](references/vendor-route-checklist.md).

## Summary: expectations and `--update-expected`

| Developer intent | Expectations (`validation/expected/`) | Runs |
| --- | --- | --- |
| **Regression check** (“did I break anything?”) | Capture from Port on **pre-change** code (main/base), **or** use snapshots already committed in the repo | **1)** `make run-mock-validation … --update-expected` on base **if** baselines are missing or they asked to refresh baseline from main. **2)** `make run-mock-validation …` **without** the flag on **their branch** with changes—real validation / compare. |
| **Everything else** (bootstrap, new scenario, intended mapping change, vendor contract, validate / verify) | Agent **writes JSON by hand** from mocks + mapping + client transforms **before** any compare run | Always **without** `--update-expected` (prove prediction vs integration; never seed from run). |

Never use `--update-expected` on the same run that compares the PR against a baseline it would
overwrite. Never use the flag to hide 4xx, 0-entity failures, or mapping bugs.

If the runner auto-seeds when `expected/` is empty, treat that as invalid for the agent: hand-write
or complete the regression **step 1** capture on base instead.

## Execution boundaries

| Agent does | Agent does NOT |
| --- | --- |
| Read vendor API docs **then** the integration client for each mocked endpoint | Define mock success conditions from client code alone when docs require more |
| Align mock matchers with [vendor-route-checklist.md](references/vendor-route-checklist.md) | Add fallback routes (e.g. path-only 200 after a 400 route) so the unfixed client passes |
| Read the integration code and the vendor API docs | Ask for or use 3rd-party vendor credentials |
| Write files under `integrations/<name>/validation/` | Change integration code to make validation pass, or without telling the developer why |
| Mark every route it writes `verified: false` | Present made-up fixtures as recorded vendor responses |
| **Regression check:** baseline with `--update-expected` on pre-change code when needed, then compare on their branch without the flag | Use `--update-expected` on the PR compare run |
| **Other cases:** hand-write all `validation/expected/` before running | Run compare with empty `expected/` or use `--update-expected` outside regression baseline capture |
| Use the validation report's `error` for setup failures | Read, log, or paste Port or vendor secret values from `.env` or tool output |
| Tell the developer which snapshot fields you predicted and why (non-regression) | Copy run output into snapshots to make a scenario pass without their review |
| Report Port leftovers | Delete Port resources by hand |
| Run each selected scenario once per validation request | Rerun `make run-mock-validation` to work around 4xx/0-entity contract failures or DSP flakiness without the developer asking |
| Treat an expected **FAIL** on the base branch (vendor contract mode) as a successful harness check | Call that failure a "mock bug" and loosen routes to get green |
| Stop if [unsupported](references/unsupported-integrations.md) | Bootstrap or run mock for those folders |

## Modes (per kind)

Validation is per **kind**, not per PR. A single change can mix modes. Details in
[references/expected-entities.md](references/expected-entities.md).

| Mode | When | `validation/expected/` |
| --- | --- | --- |
| **Intended change** | New/changed mapping, blueprint property, kind, selector | Hand-written **before** run (no `--update-expected`) |
| **Regression** | Client, auth, pagination, retries, refactors, deps—entities should stay the same | Baseline via **regression workflow** (committed files or `--update-expected` on pre-change); compare on PR **without** the flag |
| **Vendor contract** | Mocks enforce vendor rules; client may not comply yet | Hand-written success path **before** run; unfixed branch may **fail**—do not loosen mocks |

Declare the mode for each kind in step 1 before preflight or runs.

## Regression check workflow

When the developer asks for a **regression check** (or “did I break anything?”):

1. **Baseline**
   - If `validation/expected/<scenario>/` already has reviewed JSON in the repo for each
     scenario you will run, use it—**skip** to step 2.
   - Otherwise run on **pre-change** code (e.g. `main` or their named base revision): mock +
     `make run-mock-validation … --update-expected` per scenario after a **successful** resync.
     Have them review written files before treating them as baseline (commit optional).
2. **Compare on their branch** (current changes): mock + `make run-mock-validation …`
   **without** `--update-expected`. Report `matched` or explain each `entity_diff`.
3. If they later say the diff is **intentional**, hand-edit snapshots or run **with**
   `--update-expected` on that branch only when they explicitly ask to **re-baseline**.

## Steps

### 1. Scope

Determine the integration name (`integrations/<name>/`). If it is
[unsupported](references/unsupported-integrations.md), stop.

**No validation yet:** If `integrations/<name>/validation/scenarios.yaml` or
`validation/mock/` is missing, or the developer asked to add validation, follow
[references/bootstrapping-validation.md](references/bootstrapping-validation.md), then
continue with step 2.

**Scenario selection:** Read `git diff` for the integration when present. Pick scenarios whose
`kinds` or `routes` cover the change. Run all when the change is broad or validation was just
bootstrapped.

**Mode per kind** and **regression vs hand-write:** Use the [Summary](#summary-expectations-and---update-expected) table. If they asked only for regression check, skip hand-write unless baseline already exists.

### 2. Validate routes against vendor docs

Before writing or changing mock routes, complete
[references/vendor-route-checklist.md](references/vendor-route-checklist.md) for every
endpoint in the scenario (including prerequisite calls).

### 3. Preflight

Run this **before** mock port selection, `run-mock-server`, or `make run-mock-validation`.

1. **Tooling** — repo root `.venv/` and integration venv (`make install`).
2. **Expectations ready**
   - **Regression check:** baseline exists (committed) **or** plan step 1 capture on pre-change
     with `--update-expected`.
   - **All other requests:** hand-written `validation/expected/<scenario>/*.json` for every
     scenario you will run (step 4). Do not start compare runs with empty `expected/`.
3. **Client–mock alignment** — happy-path calls on the **current branch** match doc-correct
   routes only.

### 4. Write the expectation (non-regression and vendor contract)

Skip when the request is **regression-only** and baselines already exist or will come from
pre-change `--update-expected`.

Otherwise create or edit `validation/expected/<scenario>/<blueprint>.json` **before** running:
bootstrap, new scenario, intended change, vendor-contract success path—per
[references/expected-entities.md](references/expected-entities.md).

### 5. Run

[running-validation.md](references/running-validation.md) (*The loop*): mock up, one scenario at a time.

- **Regression compare (step 2):** no `--update-expected`.
- **Regression baseline capture (step 1):** `--update-expected` after successful resync on
  pre-change code only.
- **All other validation:** no `--update-expected`.

### 6. Act on each report

| Report says | Do |
| --- | --- |
| `status: error` | Setup problem. Show `error` and stop. |
| `comparison.status: matched` on regression compare | No entity regression for that scenario. |
| `comparison.status: different` on regression compare | Explain `entity_diff`; don't overwrite on that run. |
| `comparison.status: different` on intended-change / hand-written expected | Fix wrong prediction or report integration bug. |
| Vendor contract + unfixed client + 4xx / 0 entities | Expected FAIL; report harness success. |
| No snapshots before compare; `matched` after empty `expected/` | Invalid; hand-write or regression baseline capture, rerun compare. |

### 7. Summarize

One line per scenario; modes per kind; for hand-written expected, what you predicted; for
regression, whether baseline was repo vs captured on pre-change; Port leftovers if any.
