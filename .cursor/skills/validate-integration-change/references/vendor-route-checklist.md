# Vendor route checklist (docs-first)

Use this **before** writing or changing `validation/mock/routes/*.yaml`. Vendor API
documentation is the source of truth for what the mock must enforce. Integration client
code is checked **after** docs, to see whether the branch under test actually sends the
requests the docs require.

Use Context7 or the vendor's official docs when the API is unclear. Link each endpoint in
`validation/models/*.py` via `source` and `endpoint`.

## Per endpoint in the scenario

For every HTTP call the scenario must cover (including prerequisite calls such as resolving
`cloudId` / `siteId`):

| Check | From docs | From client (branch under test) |
| --- | --- | --- |
| Method and path | Required | Must match what client calls, or report a client bug |
| Required query, path, body, headers | List each; note newly mandatory params | Client must send them for a **pass**; if missing, expect **FAIL** |
| Documented error when a required input is missing | Status (e.g. 400) and body shape if known | Mock should return that status; do not add a success route that bypasses it |
| Pagination | Param names (`cursor`, `page`, etc.) | Same params on every page the client sends |
| Success response | Fields the mapping reads | Body fixtures include those fields |

## Client vs docs diff

After filling the table:

1. **Client matches docs** — one success route that matches required params (listed **last**
   among routes that share path/method; see [mock route ordering](#mock-route-ordering)).
2. **Client behind docs** (e.g. mandatory `siteId` not sent) — mock enforces docs anyway;
   keep error + success routes; **do not** add a permissive success route. Expect scenario
   **FAIL** on the unfixed branch; success only after integration code changes.
3. **Client disagrees with docs** (path/method/verb) — stop and ask the developer; do not
   infer behavior from code alone.
4. **Docs unclear** — mark routes `verified: false`; state assumptions in the summary.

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

## Mandatory vendor parameters (example pattern)

List teams requires `siteId` (cloud ID):

```yaml
routes:
  - id: list-teams-missing-site-id
    verified: false
    request: {method: GET, path: /.../teams}
  response: {status: 400, body: {...}}

  - id: list-teams-with-site-id
    verified: false
    request:
      method: GET
      path: /.../teams
      query: {siteId: fake-cloud-id}
    response: {status: 200, body_file: ...}
```

Prerequisite: another route serves whatever the client uses to resolve `siteId` (e.g.
`GET /_edge/tenant_info` → `cloudId`).

## Anti-patterns

| Do not | Why |
| --- | --- |
| Add a path-only 200 route "until code is fixed" | Masks vendor errors; validation passes on broken client |
| Derive required query params only from current client | Code may be behind vendor breaking changes |
| Re-run until entities match after 400 in sail logs | Hides contract failure; fix code or acknowledge expected FAIL |
| `--update-expected` when 0 entities due to fetch 4xx | Snapshots should reflect success path only |
