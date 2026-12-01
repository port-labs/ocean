# Vendor route checklist (docs-first)

Use this **before** writing or changing `validation/mock/routes/*.yaml`. Mocks follow **vendor
docs**, not the current client; compare client code only to predict pass vs expected FAIL. Do not
change integration code or loosen mocks just to get a green run unless the developer asked
([Boundaries](../SKILL.md#boundaries) in **validate-integration-change**). Link each endpoint in
`validation/models/*.py` via `source` and `endpoint`.

## Per endpoint in the scenario

For every HTTP call the scenario must cover (including any others the flow depends on):

| Check | From docs | From client (branch under test) |
| --- | --- | --- |
| Method and path | Required | Must match what client calls, or report a client bug |
| Required query, path, body, headers | List each | Client must send them for a **pass**; if missing, expect **FAIL** |
| Documented error when a required input is missing | Status and body shape if known | Mock should return that status; do not add a success route that bypasses it |
| Pagination | Param names (`cursor`, `page`, etc.) | Same params on every page the client sends |
| Success response | Fields the mapping reads | Body fixtures include those fields |

## Client vs docs diff

After filling the table, act according to the relevant option:

- **Client matches docs** — one success route that matches required params (listed **last**
  among routes that share path/method; see [mock route ordering](#mock-route-ordering)).
- **Client behind docs** — mock enforces docs anyway; keep error + success routes; **do not**
  add a permissive success route. Expect scenario **FAIL** on the unfixed branch; success only
  after integration code changes.
- **Client disagrees with docs** (path/method/verb) — stop and ask the developer; do not infer
  behavior from code alone.
- **Docs unclear** — mark routes `verified: false`; state assumptions in the summary.

## Mock route ordering

The mock server picks the **last** matching route when several match
(`tools/integration_validation/mock_server/README.md`).

- Put **stricter** matchers first (required query/body).
- Put **success (200)** routes with required params **last** among routes on the same
  path/method.
- For **mandatory query params**, use an error route for path/method with **no** success
  matcher on that param (or no param), then a success route with `query:` containing the
  param. **Never** add a second path-only success route listed after the error route — it
  would mask the error.

## Anti-patterns

| Do not | Why |
| --- | --- |
| Loosen success routes so requests that docs would reject still get 200 | Hides real client gaps; see [Boundaries](../SKILL.md#boundaries) |
| Define required inputs from the client instead of docs | Today's code may lag the vendor; the mock won't catch the drift |
