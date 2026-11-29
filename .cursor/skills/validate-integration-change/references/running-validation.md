# Running integration validation

How to run an integration's validation scenarios end to end. This loop needs an existing
`validation/`; if there isn't one, follow [bootstrapping-validation.md](bootstrapping-validation.md)
first.

Source of truth for formats and behavior:
- `tools/integration_validation/runner/README.md` (scenarios, expected entities, report, exit codes)
- `tools/integration_validation/mock_server/README.md` (routes, matching, admin API)

## Prerequisites

### Tooling

- Repo root venv exists (`.venv/` at the repo root): it runs the runner and the mock.
- The integration's venv exists (`make install` in `integrations/<name>/`): the runner uses
  its `ocean`.

Never ask for 3rd-party vendor credentials for validation runs.

## One run, honest outcomes

Run each scenario **once** per validation request unless the developer asks to retry after
you change fixtures or they ask to re-verify.

Do **not** re-run to obtain `comparison.status: matched` when:
- Sail logs show **4xx** responses from the mock base URL and **0 raw results** (vendor
  contract failure — fix client or report expected FAIL, do not loosen mocks).
- The only change between runs is hoping DSP will materialize catalog entities.

If resync completed, mocks matched, sail log shows **DSP mode** and **0 entities** with no
4xx, entity comparison may be inconclusive on DSP orgs. Report that once. Use
`OCEAN__PROCESSING_MODE=ocean-core` and `OCEAN__LAKEHOUSE_ENABLED=false` in the subprocess
environment only when the developer explicitly wants catalog assertions — not to hide 4xx
fetch failures.

## Mock port selection

Default mock port is **9000**. Something else may already bind it (a stale mock, another
app). The agent must pick a working port before loading scenarios and running `make run-mock-validation`.

1. From `integrations/<name>/`, try ports in order **9000, 9001, 9002, …** up to **9010**
   (or until one succeeds):

   ```bash
   PORT=9000 make run-mock-server   # background; default PORT is 9000 when omitted
   ```

2. After a short wait, probe the admin API:

   ```bash
   curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:<port>/__admin/journal
   ```

   - **2xx** → use this `<port>` as `MOCK_PORT` for the rest of the session.
   - **Non-2xx or connection refused** → stop the background job if it exited; try the next
     port. If the Makefile process failed immediately with **address already in use** /
     `errno 48`, do not assume something on that port is *this* mock — try the next port.
   - If another mock is already healthy on 9000 (journal returns JSON), you may reuse it;
     still pass `--mock-base-url http://127.0.0.1:9000` on `make run-mock-validation` so the runner
     matches the integration subprocess.

3. Set `MOCK_BASE_URL=http://127.0.0.1:<MOCK_PORT>` and use it for every admin `curl` and
   for `make run-mock-validation ARGS="... --mock-base-url $MOCK_BASE_URL"`.

4. When stopping the mock at the end, kill only the process you started on `MOCK_PORT`
   (for example `lsof -ti :$MOCK_PORT`), not every listener on 9000, unless you started on
   9000 and are sure it is yours.

Tell the developer which port was used if it was not 9000.

## The loop

All `make` commands run from `integrations/<name>/`. Complete **Mock port selection** first.

1. **Start the mock** in the background on `MOCK_PORT` (see above).

2. **For each scenario, one at a time** (the mock serves one scenario's routes at a time):

   a. Read the scenario's `routes` list from `validation/scenarios.yaml`.

   b. Load them. This also resets the journal, call counts and sequences:

      ```bash
      curl -s -X POST "$MOCK_BASE_URL/__admin/scenario" \
        -H 'Content-Type: application/json' \
        -d '{"routes": ["routes/team.yaml", "routes/user.yaml"]}'
      ```

      A 4xx answer means a route file is invalid; the message names the file.

   c. Run the scenario with an absolute report path and the same mock base URL:

      ```bash
      make run-mock-validation ARGS="--scenario happy_path --mock-base-url $MOCK_BASE_URL --report /tmp/validate-<name>-happy_path.json"
      ```

      Default: **no** `--update-expected` (hand-written expected, or regression compare on the PR
      branch). Add `--update-expected` only for **regression baseline capture** on pre-change code,
      or an explicit re-baseline (skill *Summary*).

3. **Stop the mock** you started when done, also after a failure.

Exit codes: `0` passed, `1` validation failed, `2` setup error (the report's `error` says why).

## Reading the report

The report is written on every exit, including setup errors.

| Field | Meaning |
| --- | --- |
| `status` | `passed`, `failed`, or `error` (setup or Port error; see `error`) |
| `scenarios[].passed` | `true` only when `ocean sail` completed, entity comparison is `matched`, and there are no unmatched mock requests (unless `expect.unmatched_requests: allow`). Does not consult `collection.resync_status` directly. |
| `scenarios[].integration` | `returncode`, `timed_out`, `stdout_tail`, `stderr_tail` of `ocean sail` |
| `scenarios[].collection.resync_status` | What Port reports for the resync: `completed`, `failed`, `aborted`, `running`, or `missing`. When not `completed`, the runner does not write or refresh snapshots in `validation/expected/`. |
| `scenarios[].collection.mock.unmatched_requests` | Requests no route matched; they fail the scenario unless it sets `expect.unmatched_requests: allow` |
| `scenarios[].collection.mock.unused_routes` | Loaded routes the integration never called |
| `scenarios[].comparison.status` | `matched` or `different` only (`tools/integration_validation/runner/core/statuses.py`) |
| `scenarios[].comparison.expected_dir` | Directory of snapshot JSON files compared for this scenario |
| `scenarios[].comparison.entity_diff` | Populated when status is `different`: per blueprint, `added`, `removed`, `changed` (field path, expected, actual) |
| `scenarios[].unverified_routes` | Routes marked `verified: false` |
| `scenarios[].port.cleanup_leftovers` | Port resources the run could not delete |

Populate `validation/expected/` before a compare run: **hand-written** for bootstrap, validate,
and intended change; **regression** = committed baselines or `--update-expected` on pre-change
code first, then compare on the PR branch without the flag ([expected-entities.md](expected-entities.md)).
Do not rely on the runner auto-seeding empty `expected/`.

## Known limits

- Response bodies are returned as written: there is no `{{base_url}}` templating, only
  `{param}` path parameters in `body_file` names. An integration that follows absolute
  "next page" URLs from the response cannot be paginated against the mock yet. Say so
  instead of working around it.
- `--update-expected` overwrites `validation/expected/<scenario>/` from a successful resync.
  - **Use** on **pre-change** code when capturing a regression baseline (regression-check workflow).
  - **Optional** when the developer explicitly asks to re-baseline after an intentional entity change.
  - **Never** on bootstrap/validate/intended-change compare runs, on the PR regression compare run,
    or to paper over vendor-contract 4xx / 0-entity failures.
