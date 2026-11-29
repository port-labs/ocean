---
name: validate-integration-change
description: Validate an Ocean integration with mock-backed scenarios against Port, and create those scenarios when they don't exist yet (validation/ folder with response models, mock routes, scenarios.yaml and expected entities). Use when the developer asks to validate, verify, trust local runs or check an integration change, or to add validation, mock scenarios or validation fixtures to an integration. Requires the integration name (folder under integrations/). Stop first if unsupported—see references/unsupported-integrations.md.
---

# Validate Integration Change

Run an integration's validation scenarios against the mock vendor API and a real Port
org, then tell the developer what changed and what to do about it. If the integration has
no validation yet, build it first.

Running the scenarios is described in
[references/running-validation.md](references/running-validation.md). Read it first.
Building `validation/` from scratch is described in
[references/bootstrapping-validation.md](references/bootstrapping-validation.md). When to
write expected entities and when to leave them frozen is described in
[references/expected-entities.md](references/expected-entities.md).
Mock routes must follow vendor docs first:
[references/vendor-route-checklist.md](references/vendor-route-checklist.md).

## Execution boundaries

| Agent does | Agent does NOT |
| --- | --- |
| Read vendor API docs **then** the integration client for each mocked endpoint | Define mock success conditions from client code alone when docs require more |
| Align mock matchers with [vendor-route-checklist.md](references/vendor-route-checklist.md) | Add fallback routes (e.g. path-only 200 after a 400 route) so the unfixed client passes |
| Read the integration code and the vendor API docs | Ask for or use 3rd-party vendor credentials |
| Write files under `integrations/<name>/validation/` | Change integration code to make validation pass, or without telling the developer why |
| Mark every route it writes `verified: false` | Present made-up fixtures as recorded vendor responses |
| Run the mock and the scenarios, and explain entity diffs | Run `--update-expected` without the developer's approval |
| Use the validation report's `error` for setup failures | Read, log, or paste Port or vendor secret values from `.env` or tool output |
| Write expected entities by hand, from the mapping and mock data, for kinds the change is meant to alter | Touch `validation/expected/` for kinds in regression mode |
| Flag snapshot files the runner writes on a scenario's first successful resync | Copy actual results into snapshots to make a scenario pass, or commit `validation/expected/` without the developer's review |
| Report Port leftovers | Delete Port resources by hand |
| Run each selected scenario once per validation request | Rerun `make run-mock-validation` to work around 4xx/0-entity contract failures or DSP flakiness without the developer asking |
| Treat an expected **FAIL** on the base branch (vendor contract mode) as a successful harness check | Call that failure a "mock bug" and loosen routes to get green |
| Stop if [unsupported](references/unsupported-integrations.md) | Bootstrap or run mock for those folders |

## Modes (per kind)

Validation is per **kind**, not per PR. A single change can mix modes. How to write
snapshots and handle diffs is in [references/expected-entities.md](references/expected-entities.md).

| Mode | When | `validation/expected/` |
| --- | --- | --- |
| **Intended change** | The change is meant to alter entities: a new kind, a new or changed blueprint property or relation, a mapping change in `port-app-config.yaml`, a new selector option | Agent writes affected blueprints and fields by hand **before** the run |
| **Regression** | The change must not alter entities: client, auth, pagination, retries, refactors, dependency bumps | Frozen—no create, edit, or `--update-expected` |
| **Vendor contract** | Mocks model a vendor requirement (new mandatory param, new prerequisite call, breaking API). Often paired with a client fix PR | Expectations describe **success** after the client complies; on the unfixed branch the scenario **should fail** (0 entities, 4xx in logs). Do not loosen mocks |

Declare the mode for each kind in step 1 before preflight or runs.

## Steps

### 1. Scope

Determine the integration name (`integrations/<name>/`). If it is
[unsupported](references/unsupported-integrations.md), stop.

**No validation yet:** If `integrations/<name>/validation/scenarios.yaml` or
`validation/mock/` is missing, or the developer asked to add validation, follow
[references/bootstrapping-validation.md](references/bootstrapping-validation.md), then
continue with step 2.

**Scenario selection:** Read `git diff` for the integration when present. Note which kinds,
endpoints and mappings changed, then pick the scenarios whose `kinds` or `routes` cover them.
Run all scenarios when the change is broad (client, auth, pagination, `port-app-config.yml`)
or when validation was just bootstrapped.

**Mode per kind:** Using [Modes (per kind)](#modes-per-kind) and
[references/expected-entities.md](references/expected-entities.md), pick a mode for each kind
from the diff. Use **Vendor contract** when updating mocks for vendor breaking changes without
changing client code in the same request, or when the developer says validation should fail
until a fix lands. Tell the developer what you picked; ask when it isn't clear.

### 2. Validate routes against vendor docs

Before writing or changing mock routes, complete
[references/vendor-route-checklist.md](references/vendor-route-checklist.md) for every
endpoint in the scenario (including prerequisite calls). Use official vendor docs (Context7
when needed). When the developer links a vendor announcement, treat it as authoritative for
mandatory params and errors.

Skip re-research only when existing `validation/models/*.py` `source` URLs already cover
the endpoint and the change does not affect that contract.

### 3. Preflight

Run this **before** mock port selection, `run-mock-server`, or `make run-mock-validation`.

1. **Tooling** — repo root `.venv/` and the integration venv (`make install` in
   `integrations/<name>/`). Stop and name what is missing.
2. **Baseline for regression kinds** — every scenario covering a regression kind must
   already have snapshots in `validation/expected/<scenario>/`. If one doesn't, stop for
   that scenario: a first run would seed from itself and prove nothing. The exception is a
   scenario you just bootstrapped, where seeding is the point.
3. **Client–mock alignment** — for each happy-path route, trace the client (and exporters)
   on the **current branch**: method, path, query/body. Confirm only the doc-correct success
   route can match those calls. If the client does not yet send required params, state that
   the scenario is **expected to fail** until the client change merges; do not add permissive
   routes.

Vendor API secrets are not required for mock-backed validation when `scenarios.yaml` supplies
`integration_config`.

### 4. Write the expectation (intended-change and vendor-contract kinds)

Following [references/expected-entities.md](references/expected-entities.md), edit
`validation/expected/<scenario>/<blueprint>.json` by hand before running: only the
blueprints and fields the change affects, predicted from the mapping and the mock **success**
bodies, not from a run. For **Vendor contract**, expectations describe the successful sync
after the client meets the API; an unfixed branch may collect 0 entities — that is not a
reason to empty or delete expectations. Skip this step when every kind is in regression mode.

### 5. Run

Run [references/running-validation.md](references/running-validation.md) (*The loop*): start the mock,
run each selected scenario once, then stop the mock. If port 9000 is busy, start the mock on the next
free port (9001, 9002, …), pass `--mock-base-url` on every `make run-mock-validation`, and use that base
URL for admin `curl`s.

### 6. Act on each report

| Report says | Do |
| --- | --- |
| `status: error` | Setup problem. Show `error` and stop. |
| `scenarios[].integration.returncode` not 0, or `integration.timed_out` | Read `stderr_tail`. Code bug: report it. Config bug in the scenario: fix it and summarize what changed. |
| `collection.mock.unmatched_requests` | The integration calls an endpoint the mock lacks. Add a model, route and body following bootstrapping and [vendor-route-checklist.md](references/vendor-route-checklist.md); reload the scenario on the mock before the next run (only when the developer asks for another run). |
| Sail log: HTTP **4xx** to `mock_base_url`, **0 raw results**, `entity_counts` 0, vendor contract mode | **Expected FAIL** on unfixed client. Do not loosen mocks. On the fix branch, debug wrong param value or missing prerequisite route. |
| No `validation/expected/<scenario>/` yet, resync completed, `comparison.status: matched` | Only expected right after bootstrapping: the runner wrote snapshots from this resync (`comparison.expected_dir`). Flag them for review—they are a baseline, not proof the mapping is correct. |
| `comparison.status: different` on an intended-change kind | For each `entity_diff` entry, decide whether your prediction or the integration is wrong. Fix a wrong prediction and say what you misread; report an integration bug without changing the snapshot. |
| `comparison.status: different` on a regression kind | A regression until proven otherwise. Explain each `entity_diff` entry and the code change that likely caused it. Don't edit the snapshots. |
| `comparison.status: different` on vendor contract + unfixed client | Report as harness success: mocks enforce docs; client must catch up. |
| `collection.resync_status` not `completed` | Snapshots were not written or updated this run. Read `resync_status`, `integration` logs, and `stderr_tail`; report likely causes, any scenario-side fixes, and treat entity comparison as inconclusive until resync completes. |
| Resync completed, mocks matched, **0 entities**, DSP in sail logs, no 4xx | Catalog check inconclusive ([running-validation.md](references/running-validation.md)). Report once; use `OCEAN__PROCESSING_MODE=ocean-core` only if the developer explicitly wants catalog assertions — not to mask 4xx failures. |
| `port.cleanup_leftovers` | List what is left in Port so the developer can delete it. |

### 7. Summarize

Keep it short:
- One line per scenario: passed or failed, and why.
- The mode used for each kind: for intended changes, the snapshot fields you wrote by hand
  and why; for regression kinds, whether anything changed; for vendor contract, whether FAIL
  was expected on this branch.
- Docs URLs used per endpoint ([vendor-route-checklist.md](references/vendor-route-checklist.md))
  and client vs docs gaps.
- If validation was bootstrapped: scenarios and what each covers, and assumptions where docs
  were unclear.
- Fixtures you added (all `verified: false`) and what they assume about the vendor API.
- Snapshot files under `validation/expected/` that you edited or the runner seeded, which need the developer's review.
- Port leftovers, if any.
