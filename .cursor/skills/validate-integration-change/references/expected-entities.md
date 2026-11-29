# Expected entities

**When to hand-write vs `--update-expected`:** skill section *Expectations and `--update-expected`*.

Snapshot format and comparison: `tools/integration_validation/runner/README.md` (*Expected entities*).

## Modes from the diff

- **Intended:** `port-app-config.yaml`, blueprints, new kinds in `main.py` (or mapping-relevant client changes).
- **Regression:** client/exporter/auth/pagination/refactor-only changes.
- **Vendor contract:** mocks document API rules; hand-write **success** expectations; unfixed branch may get 0 entities — don't empty snapshots.

Ask when unclear.

## Hand-write (required for non-regression compare)

1. Mapping (`port-app-config.yaml`, scenario `port_app_config_overrides`) + mock success bodies.
2. JQ and client transforms → entities: `identifier`, `properties.*`, `relations.*`, `team`.
3. `validation/expected/<scenario>/<blueprint>.json` — real blueprint id, sorted keys, explicit `null` where needed.
4. On mixed PRs, don't edit snapshots for regression-only kinds.

**After a diff:** fix a wrong prediction or report a bug — don't use `--update-expected` for intended/bootstrap work.

**Re-baseline:** hand-edit or `--update-expected` only when the developer explicitly asks (see skill).

## Bootstrap

After mocks and `scenarios.yaml`, hand-write full expected per scenario before the first compare run.
