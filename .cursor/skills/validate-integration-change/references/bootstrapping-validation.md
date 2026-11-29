# Bootstrapping integration validation

Build `integrations/<name>/validation/` so the integration can be validated against a
mock vendor API and a real Port org, without vendor credentials.

Formats are defined in `tools/integration_validation/runner/README.md` and
`tools/integration_validation/mock_server/README.md`. Made-up examples of every file are in
[examples.md](examples.md). Running the scenarios is described in
[running-validation.md](running-validation.md).

## 1. Understand the integration

Read `.port/spec.json`, `.port/resources/port-app-config.yaml`,
`.port/resources/blueprints.json`, the client and the exporters. Write down:
- The config key that sets the vendor base URL (for `integration_config` in scenarios).
- Auth: which headers or query parameters the client sends.
- Per kind: the endpoints called, pagination style, and selector options.

This list is **input** to [vendor-route-checklist.md](vendor-route-checklist.md), not a
substitute for vendor docs.

## 2. Vendor docs and response models

Complete [vendor-route-checklist.md](vendor-route-checklist.md) for each endpoint, **then**
write a pydantic model in `validation/models/<resource>.py` from the vendor docs (not from
guessing from client code). Put the docs URL in `source` and the endpoint in `endpoint`.
Include only fields the mappings or the client read, plus `id`-like fields.

## 3. Mock routes and bodies

- One route file per resource in `validation/mock/routes/<resource>.yaml`.
- Large or reused bodies go to `validation/mock/bodies/<resource>/`; small ones inline.
- Set `response_model` on every success response and `verified: false` on every route.
- Match on what distinguishes requests: method, path, and required query/body/pagination
  parameters per docs. Don't match on auth header values.
- Use realistic but fake data: no real names, emails or tokens.
- Response bodies are not templated. If the client follows absolute "next page" URLs from
  the response body, tell the developer that pagination can't be mocked yet, and mock a
  single page instead.

### Mandatory vendor parameters

When docs require a query, body, or header (including newly mandatory params):

1. Add an **error** route for the same method/path when the param is missing (documented
   status, e.g. 400).
2. Add a **success** route with matchers for the required param values the scenario uses.
3. Order routes so **success with required params is last** on that path/method (mock server:
   last match wins). **Do not** add a path-only success route after an error route.

See the pattern in [vendor-route-checklist.md](vendor-route-checklist.md).

The same rules apply when adding a route for an `unmatched_requests` entry on an existing
`validation/`.

## 4. Scenarios

Write `validation/scenarios.yaml`. Put the fake credentials and `{{mock_base_url}}` under
`defaults.integration_config`. Add only the scenarios that apply:

| Scenario | Covers |
| --- | --- |
| `happy_path` | Every kind, one or two pages |
| `<kind>_pagination` | The client walks all pages and stops |
| `<kind>_rate_limit` | A `sequence` with 429 and then 200; the resync still completes |
| `<kind>_empty` | An empty list; no entities and no errors |
| `<kind>_<selector>` | A selector variant via `port_app_config_overrides` |

Load routes for **prerequisite** vendor calls in the same scenario (e.g. tenant info before
teams list with `siteId`).

## 5. Expected entities, then first run

For **each** scenario, write `validation/expected/<scenario>/<blueprint>.json` by hand before
any `make run-mock-validation`—same rules as [expected-entities.md](expected-entities.md)
(evaluate JQ from mock success bodies and `port-app-config.yaml`, including client
transformations). One file per blueprint the scenario's kinds map to.

Do **not** run validation with an empty `validation/expected/<scenario>/` to "discover" what
Port returns. The runner may auto-seed missing snapshots and report `matched`, which does not
prove the mapping was reasoned about.

Then run every scenario with the loop in [running-validation.md](running-validation.md)
**without** `--update-expected` to compare hand-written expected vs the integration.

`--update-expected` is **not** used for bootstrap. It is for **regression baseline capture** on
pre-change code when the developer asked for a regression check and baselines are not already in
the repo ([expected-entities.md](expected-entities.md)).

Fix unmatched requests (a missing or wrong route) when you can without guessing vendor
behavior, then report which scenarios still need a run.
