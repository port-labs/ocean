# Expected entities

Snapshot format and comparison: `tools/integration_validation/runner/README.md` (*Expected entities*).

Declare **modes per kind** in skill step 1. A PR can mix modes.

## Expectations and `--update-expected`

| Developer intent | `validation/expected/` | Runs |
| --- | --- | --- |
| **Regression check** (no behavior change) | Committed snapshots, **or** capture on **pre-change** revision | (1) `--update-expected` on base if baselines missing (2) **no flag** on their branch — compare only |
| **Everything else** (bootstrap, validate a change, mapping/blueprint work, vendor contract) | Agent **hand-writes** JSON from mocks + mapping + client logic **before** compare | **No flag** |

Rules: never `--update-expected` on the PR compare run; never to hide 4xx / 0 entities / mapping bugs. If `expected/` is empty, do not treat runner auto-seed as validation—hand-write or capture baseline on pre-change first.

**Regression flow:** baseline (repo or `--update-expected` on pre-change) → compare on branch without the flag → re-baseline with flag or hand-edit only if the developer explicitly asks after an intentional diff.

The runner may auto-seed empty `expected/` when resync completes; that is not validation by itself.

## Modes (per kind)

| Mode | Typical diff signal | Snapshots |
| --- | --- | --- |
| **Intended** | Mapping, blueprints, new kinds | Hand-write affected fields before run |
| **Regression** | Client, auth, pagination, refactors | Frozen; use [Expectations](#expectations-and---update-expected) regression rows |
| **Vendor contract** | Mocks/routes enforce API rules | Hand-write success path only; unfixed client may fail (0 entities OK)—do not loosen mocks or clear snapshots |

**Diff heuristics** (when the table is unclear):

- **Intended** — `port-app-config.yaml`, blueprints, new kinds in `main.py`, mapping-relevant client changes.
- **Regression** — client/exporter/auth/pagination/refactor only.
- **Vendor contract** — new or changed `validation/mock` routes enforcing vendor docs.

Ask when still unclear.

## Hand-write JSON (non-regression compare)

1. Mapping (`port-app-config.yaml`, scenario `port_app_config_overrides`) + mock success bodies.
2. JQ and client transforms → entities: `identifier`, `properties.*`, `relations.*`, `team`.
3. `validation/expected/<scenario>/<blueprint>.json` — real blueprint id, sorted keys, explicit `null` where needed.
4. On mixed PRs, don't edit snapshots for regression-only kinds.

**After `comparison.status: different`:** fix a wrong prediction or report an integration bug — don't use `--update-expected` for intended/bootstrap work.

**Re-baseline:** hand-edit or `--update-expected` only when the developer explicitly asks.

## Bootstrap

After mocks and `scenarios.yaml`, hand-write full `validation/expected/` per scenario before the first compare run ([running-validation.md](running-validation.md)).

## Report outcomes (entity comparison)

| Outcome | Action |
| --- | --- |
| `status: error` | Show report `error`; stop |
| `matched` (regression compare) | No entity regression |
| `different` (regression) | Explain `entity_diff`; don't overwrite |
| `different` (hand-written expected) | Fix prediction or report integration bug |
| Vendor contract + 4xx / 0 entities on unfixed client | Expected FAIL |
| Compare with empty `expected/` and false `matched` | Invalid run — fix expectations, rerun |

Field meanings for mock and Port collection: [running-validation.md](running-validation.md) *Reading the report*.
