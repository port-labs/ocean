# Expected entities

Declare modes in the skill (*Modes (per kind)*) before running. Snapshot format:
`tools/integration_validation/runner/README.md` (*Expected entities*).

## Two ways to get `validation/expected/`

| Case | How expectations are produced |
| --- | --- |
| Developer asks for a **regression check** | **Pre-change:** run with `--update-expected` on base/main if baselines are missing or they want a fresh capture. **Or** use JSON already in the repo. **Then** compare on their branch **without** the flag. |
| **All other work** (bootstrap, validate, intended change, vendor contract) | Agent writes `validation/expected/<scenario>/*.json` **by hand** from mocks + mapping + client code—**before** `make run-mock-validation`, never via `--update-expected`. |

## Picking modes from the diff

Intended change: `.port/resources/port-app-config.yaml`, blueprints, new kinds in `main.py`.
Regression: `clients/`, exporters, auth, pagination, refactors. When unclear, ask.

### Vendor contract

Hand-write expectations for the **success** path after the client complies. Unfixed branch may
collect 0 entities—that is often correct. Do not empty snapshots to match 0.

## Hand-written expectations (required outside regression baseline capture)

1. Read mapping (`port-app-config.yaml`, scenario `port_app_config_overrides`) and mock success bodies.
2. Evaluate JQ and client transforms for each entity: `identifier`, `properties.*`, `relations.*`, `team`.
3. Write `validation/expected/<scenario>/<blueprint>.json` (real blueprint id, sorted keys,
   explicit `null` where needed).
4. Don't touch snapshots for kinds in regression mode on the same PR unless re-baselining.

### When the run differs from the prediction

Fix a wrong snapshot after re-reading mapping/mocks, or report an integration bug. Do not use
`--update-expected` for intended change or bootstrap.

## Regression check (“did I break anything?”)

1. Ensure a baseline: committed `validation/expected/` **or** capture on pre-change code with
   `--update-expected` (successful resync; developer reviews JSON).
2. On the branch with changes, run **without** `--update-expected`. `matched` = no regression.
3. `different` → explain diffs; do not overwrite on that run.
4. Intentional entity change → hand-edit or `--update-expected` only when they ask to re-baseline.

## Bootstrap and new scenarios

After mocks and `scenarios.yaml`, hand-write full expected for each scenario before the first
compare run. Commit after developer reviews your reasoning—not from an unrequested run capture.
