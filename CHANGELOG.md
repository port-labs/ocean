# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 1.2.2 (2026-12-31)


### Bug Fixes

- Published the 1.2.1 fix, which did not reach PyPI: the HTTP client no longer holds back all server-sent events until the server closes the connection, when streaming is disabled


## 1.2.1 (2026-12-31)


### Bug Fixes

- Fixed the HTTP client holding back all server-sent events until the server closed the connection, when streaming is disabled


## 1.2.0 (2026-12-30)


### Features

- Added the defer_port_provisioning setting. When it is enabled for a SaaS integration with the Port resources origin, the integration creates its default mapping and blueprints at startup and leaves the resources uninitialized for Port to provision after the first resync, instead of waiting for Port's provisioning before ingesting


## 1.1.1 (2026-12-29)


### Bug Fixes

- Report the integration resync state as failed when any kind fails during a full resync, instead of completed


## 1.1.0 (2026-12-28)


### Improvements

- Integration definitions sync at startup no longer depends on the FACTORY_CUSTOM_EXECUTORS organization feature flag


## 1.0.1 (2026-12-28)


### Bug Fixes

- Pause identity-propagated runs and ask the user to sign in again when the provider rejects their token before it expires, instead of failing the run


## 1.0.0 (2026-12-27)


### Breaking Changes

- The FactoryExecutor contract now expects `prompt`, `sessionId` and each setting as separate action inputs instead of `task` and `settings`, and a setting declared with `sensitive_field()` must be a sensitive input too. `task` is optional


## 0.74.0 (2026-12-24)


### Features

- Added the FactoryExecutor contract (start, resume and cancel actions, settings and instructions) that an integration sets as `factory_executor` to run as a factory executor, published as the `factory-executor` definition, and the `FactoryTaskEnvelope` model of the task that its start and resume actions receive. Added `ACTION_EXECUTION_IDENTITIES` to action executors, published in the `actions` definition as the execution identities Port lets the action run with


## 0.73.0 (2026-12-24)


### Features

- At startup, integrations compare the sha256 of each of their definitions (spec, port-app-config, port-app-config-ui and actions) with the ones Port has, and send the definitions only when they differ, so Port shows the schemas of the code that is actually running. The sync is gated by the organization feature flag FACTORY_CUSTOM_EXECUTORS. It runs in the background and a failure does not affect the integration


## 0.72.0 (2026-12-24)


### Deprecations

- Deprecated the `ocean port-app-config schema` command in favor of `ocean definitions export`, which the release workflow now uses to upload every definition and their manifest


## 0.71.0 (2026-12-24)


### Features

- Added the integration definitions registry (spec, port-app-config, port-app-config-ui and actions) and the `ocean definitions export` command, which writes each definition as JSON together with a manifest of their sha256 values, so Port can tell whether a running integration matches its release


## 0.70.0 (2026-12-23)


### Improvements

- Remove the in-Ocean transform, load, and reconcile path; resync and live events only extract raw data and deliver it via lakehouse ingest and DSP lifecycle.


## 0.69.0 (2026-12-23)


### Improvements

- Ocean now always processes through the DSP path. The processing_mode and lakehouse_enabled settings are accepted but ignored, and outbound access to the Port ingest endpoint is required. Live-event webhook processing fails when lakehouse ingest fails instead of dropping the batch silently.


## 0.68.0 (2026-12-23)


### Features

- Action executors can declare ACTION_INPUTS, ACTION_ICON and ACTION_DESCRIPTION and integrations list them in `action_executors`, so their actions can be published with the JSON schema of their inputs. A new `JqObject` input type renders as format jqObject. The port_app_config schema generation moved into shared builders with no change in output


## 0.67.5 (2026-12-21)


### Bug Fixes

- Functions registered with on_resync_complete now run after a resync that was handed off to the DSP, as they do after a resync that was reconciled by Ocean. A resync_complete hook that raises is now logged and no longer fails the resync or stops the remaining hooks.


## 0.67.4 (2026-12-17)


### Improvements

- The integration testing harness now mocks the lifecycle and lakehouse ingest endpoints, derives entities from the raw data posted to the lakehouse, and approximates reconciliation deletes with the threshold, enableDelete and related-entity rules of Ocean's own reconciliation


## 0.67.3 (2026-12-17)


### Improvements

- Integration scaffolding now writes a Makefile that includes shared infra instead of symlinking it.


## 0.67.2 (2026-12-15)


### Bug Fixes

- >-
    Debian-based integration images run apt upgrades at build time so published
    images pick up OS security fixes (PORT-18969).


## 0.67.1 (2026-12-15)


### Bug Fixes

- >-
    Register resync-abort shutdown handling only on pods with resync enabled,
    so live-events and actions-processor pods no longer mark an in-flight resync as
    aborted when they shut down. (#78782337)


## 0.67.0 (2026-12-13)


### Features

- Added `UniqueList`, a pydantic list type in `port_ocean.utils.pydantic_types` that removes duplicates while preserving order


## 0.66.6 (2026-12-10)


### Bug Fixes

- Optimized bump all time


## 0.66.5 (2026-12-09)


### Improvements

- Add a unit test that get_port_diff keeps entities with the same identifier in different blueprints apart


## 0.66.4 (2026-12-09)


### Improvements

- >-
    Removed the aiostream dependency and reimplemented
    stream_async_iterators_tasks with asyncio, keeping fail-fast with sibling
    cancellation and backpressure.


## 0.66.3 (2026-12-09)


### Improvements

- >-
    Modernize type annotations across Ocean core and integrations for Ruff UP
    (pyupgrade) rules, using built-in generics and collections.abc imports.


## 0.66.2 (2026-12-08)


### Improvements

- Standardized dev linter dependency versions (black, ruff, pylint) globally across Ocean core, all integrations, and the integration cookiecutter


## 0.66.1 (2026-12-08)


### Bug Fixes

- >-
    Stop skipping the outbound IP check for every getport.io and port.io host.
    Exact hosts that should skip the check are now configured with
    OCEAN__TRUSTED_OUTBOUND_HOSTS.


## 0.66.0 (2026-12-03)


### Improvements

- >-
    Strengthen outbound HTTP IP validation in SaaS runtime for IPv6 global unicast
    and IPv4-mapped address forms.


## 0.65.1 (2026-12-01)


### Features

- Added `_local_acquire_concurrency` and `_local_release_concurrency` hooks to `RateLimitWrapper`. When Redis centralized admission is enabled, `async with` calls them to hold the in-flight slot for the full scope, including retries. Cross-pod quota waits stay in `acquire()`.

### Bug Fixes

- Fix incremental sync doing nothing for integrations whose kinds come from the customer's mapping, so those integrations now sync on the incremental interval.


## 0.65.0 (2026-11-30)


### Breaking Changes

- Drop support for yaml spec files


## 0.64.0 (2026-11-29)


### Features

- >-
    Add ``AbstractActionInput`` and ``InvalidActionParametersError`` in core so
    integrations can share action input validation from execution properties.


## 0.63.2 (2026-11-29)


### Bug Fixes

- Reject non-positive concurrency in process_in_queue instead of hanging


## 0.63.1 (2026-11-26)


### Bug Fixes

- On kind fetch failure in DSP mode, emit an ERROR extract Event Log so sync status can show the real fetch error.


## 0.63.0 (2026-11-25)


### Features

- Ask Port for the executor view of the config (resourcesView=executor) and read the optional resourceId on each resource. In DSP mode, blocks sharing a resourceId (same kind and selector) are fetched once under the first block's kind slot and the raw data carries the resourceId so DSP maps it through every block; blocks whose itemsToParse settings differ are fetched separately. resourceId is never sent back to Port in config writes. Without resourceIds, behaviour is unchanged


## 0.62.4 (2026-11-24)


### Improvements

- >-
    Repository-wide Ruff configuration now lives in a single root ruff.toml; Ocean
    core, integrations, and CLI-scaffolded integrations extend that shared config
    instead of duplicating lint rules in each pyproject.toml.


## 0.62.3 (2026-11-24)


### Bug Fixes

- >-
    Fix the application hanging after a Once-mode run finishes: force exit after a
    configurable grace period (`OCEAN__EVENT_LISTENER__EXIT_GRACE_SECONDS`),
    daemonize Port log-ship threads with a join timeout, and avoid re-flushing log
    ingest failures during shutdown.


## 0.62.2 (2026-11-23)


### Bug Fixes

- >-
    Fix mypy failure in ExecutionManager by passing status_label as a typed kwarg
    to report_run_completed instead of unpacking a dict.


## 0.62.1 (2026-11-23)


### Improvements

- >-
    Propagate should_log through action and workflow run patch, log, and completion
    helpers so integrations can silence Port API error logging on expected responses.


## 0.62.0 (2026-11-19)


### Features

- >-
    Add IncrementalStrategy.merge_params_replacing, which merges the cursor params
    after dropping the given base params the cursor supersedes (e.g. a configured
    updated_before window). merge_params is unchanged.


## 0.61.8 (2026-11-19)


### Bug Fixes

- Keep resource kind in the lake-write request body instead of the URL path so kinds containing "?" are not rejected at the ingest edge.


## 0.61.7 (2026-11-19)


### Improvements

- Include tools/integration_validation tests in the default pytest suite


## 0.61.6 (2026-11-17)


### Bug Fixes

- Set Redis socket and connect timeouts (previously unbounded) so a dead Redis connection can no longer hang the live-events consumer or the centralized rate limiter, which silently stalled the integration


## 0.61.5 (2026-11-17)


### Bug Fixes

- Add Plain API (*.plain.com) to trusted subdomains list so its hostname is not rewritten to IP in SaaS mode, preventing TLS/certificate issues


## 0.61.4 (2026-11-15)


### Bug Fixes

- Route register_raw/unregister_raw through LIVE_EVENT lakehouse ingestion and skip Ocean-core upsert/delete when DSP and lakehouse are enabled


## 0.61.3 (2026-11-15)


### Bug Fixes

- Fail runs that error during the pre-acknowledge rate-limit path instead of leaving them Queued


## 0.61.2 (2026-11-15)


### Improvements

- Remove the unused AWS_V3_CUSTOM_KINDS_ENABLED value from IntegrationFeatureFlag.


## 0.61.1 (2026-11-12)


### Bug Fixes

- Fix incremental DSP resyncs for repo-managed mappings by sending the mapping on resync started


## 0.61.0 (2026-11-12)


### Features

- Add `port` vault type for SaaS identity propagation, exchanging identity JWTs for downstream tokens


## 0.60.0 (2026-11-12)


### Features

- Add optional `ResourceConfig.probe_description`, published in the port-app-config kinds schema as `probeDescription` so Port can show it on test connection results (#55928397)


## 0.59.0 (2026-11-11)


### Features

- Include the custom kind slot in probe kinds and permissions when its resource config declares `probe_permissions`, and treat constrained `str` kind fields (e.g. `Field(regex=...)`) as the custom kind slot (#456453)


## 0.58.4 (2026-11-11)


### Bug Fixes

- When OAuth is enabled, POST requests are now retried on 401 with refreshed credentials for every integration, including those with a custom retry config. POST is still not retried on other errors.


## 0.58.3 (2026-11-09)


### Bug Fixes

- >-
    Acknowledge a workflow node run before pausing it for user authentication when
    the rate-limit check finds no stored user token, so Port does not offer the run
    to another claim while it waits for the user.


## 0.58.2 (2026-11-08)


### Bug Fixes

- >-
    Scaffold new integrations with .port/spec.json instead of .port/spec.yaml,
    matching every shipped integration and the registry's spec.json format.


## 0.58.1 (2026-11-05)


### Bug Fixes

- >-
    Remove the OCEAN__CENTRALIZED_RATE_LIMITER__ENABLED flag so the centralized
    rate limiter is on for every integration.


## 0.58.0 (2026-11-04)


### Features

- Decrypt AES-GCM sealed sensitive execution properties on claimed workflow integration-action node runs


## 0.57.0 (2026-11-03)


### Features

- >-
    Added optional Redis-backed centralized rate limiting in ocean-core, off unless
    OCEAN__CENTRALIZED_RATE_LIMITER__ENABLED is true. RetryTransport
    coordinates cross-pod admission by sync tier (HIGH/MEDIUM/LOW) using
    OCEAN__CENTRALIZED_RATE_LIMITER__REDIS__* (same connection model as live-events Redis).
    Integrations publish parsed vendor rate-limit state via record_centralized_rate_limit
    and pass the vendor rate-limit wrapper on RetryConfig per HTTP client; local limiters
    and retry backoff remain as fallback.


## 0.56.5 (2026-11-02)


### Improvements

- Add AWS_V3_CUSTOM_KINDS_ENABLED organization feature flag for AWS-v3 custom Cloud Control kinds


## 0.56.4 (2026-11-01)


### Improvements

- Include failure message in workflow node run output when report_run_completed fails


## 0.56.3 (2026-10-29)


### Improvements

- Preserve undeclared integration config keys so env-only overrides survive into ocean.integration_config


## 0.56.2 (2026-10-26)


### Bug Fixes

- Bumped filelock to ^4.2.1 and required opentelemetry-api >=1.45.1 to fix GHSA-v4x8-3wr5-3wq8, GHSA-567q-5qvw-pf92, GHSA-9vhv-jxww-xfm5 and GHSA-xcq7-p3pf-p88h


## 0.56.1 (2026-10-25)


### Bug Fixes

- Removed curl from the integration production images and upgraded Alpine libcurl and brotli-libs.


## 0.56.0 (2026-10-25)


### Features

- Add workflow claim support for encrypted identity access tokens


## 0.55.6 (2026-10-25)


### Improvements

- Bump fastapi to 0.162.0, prometheus-client to 0.26.0, virtualenv to 21.14.13, jq to 1.13.0, and black to 26.10.1.


## 0.55.5 (2026-10-22)


### Bug Fixes

- port-ocean now requires certifi>=2026.10.19 (GHSA-6q48-6c7w-9gw2) and virtualenv>=21.14.9 (GHSA-5vjq-rrrf-7h2q, GHSA-vxj4-q4g9-crj7, GHSA-c978-59m8-c77v, GHSA-cw65-gx24-rc82, GHSA-43mp-35q3-x3fq). Integrations pick these up through the next Ocean version bump.


## 0.55.4 (2026-10-22)


### Bug Fixes

- Force a rebuild of all integration images to solve potential vulnerability issues


## 0.55.3 (2026-10-21)


### Bug Fixes

- Still register action executors on live-events (WEBHOOKS_ONLY) pods so completion webhooks (e.g. GitHub workflow_run finished) keep calling report_run_completed


## 0.55.2 (2026-10-21)


### Bug Fixes

- Skip registering resync handlers and action executors, and disable HTTP log ingestion, when running test connection (probe)


## 0.55.1 (2026-10-20)


### Bug Fixes

- Do not fail the probe CLI/CI job when the probe reports an external (third-party) failure; only internal failures exit non-zero


## 0.55.0 (2026-10-20)


### Features

- Added sync-tier-aware backoff jitter to RetryTransport, auto-detected per pod from event-listener settings. Full/partial resync backs off more than incremental sync, and actions/live-events are unaffected, so background sync yields to user-facing work when they share rate-limit pressure on the same token. Configurable via RetryConfig.apply_sync_tier_jitter.


## 0.54.1 (2026-10-18)


### Improved Documentation

- Update README and package metadata to reflect Port's AI software factory positioning


## 0.54.0 (2026-10-13)


### Features

- Add opt-in live-event payload logging requiring both OCEAN__LIVE_EVENTS__PAYLOAD_LOGGING_ENABLED (default false) and org feature flag LIVE_EVENTS_PAYLOAD_LOGGING_ENABLED. When gates are off, live-event timestamp logs use compact identifiers; when both gates are on, full masked payloads log at DEBUG for all timestamp types including finish.


## 0.53.9 (2026-10-12)


### Bug Fixes

- Retry patch_integration(spec) while SaaS is updating; add get/upsert organization secret helpers


## 0.53.8 (2026-10-12)


### Features

- Add organization secret create/update helpers and patch_integration(spec=) support


## 0.53.7 (2026-10-11)


### Improvements

- Skip registering incremental resync handlers when incrementalSyncEnabled is false on the integration config.


## 0.53.6 (2026-10-11)


### Improvements

- Emit incremental resync trigger logs inside the event context so event_id is available for log correlation.


## 0.53.5 (2026-10-08)


### Bug Fixes

- Fixed the polling event listener skipping the startup resync when resync_on_start is enabled and the integration-state watermark is still empty


## 0.53.4 (2026-10-07)


### Bug Fixes

- Always restore the previous event context when an event raises, so a failed action run no longer leaves a dead context behind that makes every later run on that worker fail with "Port app config is not set".


## 0.53.3 (2026-10-05)


### Improvements

- Enable Ocean core smoke tests for Port workflows


## 0.53.2 (2026-10-04)


### Improvements

- Integrations now construct and register a fully built OAuth2Provider. Core no longer parses GitHub, GitLab, or Azure DevOps OAuth settings, and identity propagation requires actions processing to be enabled.


## 0.53.1 (2026-10-01)


### Improvements

- Bump compatible Ocean core dependencies, including uvicorn 0.54 and security fixes in urllib3 and PyJWT


## 0.53.0 (2026-10-01)


### Features

- Add ocean core smoke configsets that boot fake-integration per Ocean settings, with tests opting in via smoke_configset markers


## 0.52.5 (2026-10-01)


### Features

- Add INTERNAL_FAILURE probe status to distinguish Ocean/platform errors from third-party connection failures


## 0.52.4 (2026-09-28)


### Bug Fixes

- Fix quadratic-time Firebase URL pattern in the sensitive log filter that could stall the event loop when scrubbing large single-line log messages.


## 0.52.3 (2026-09-28)


### Improvements

- Add optional enableDelete on each mapping resource so reconciliation delete policy can be set per resource without changing upserts


## 0.52.2 (2026-09-23)


### Improvements

- Add event_kind=http_request to Redis stream consumer logs so live event messages match other webhook processing logs.


## 0.52.1 (2026-09-22)


### Improvements

- Remove the AWS_V3_LIVE_EVENTS_ENABLED organization feature flag now that live events are generally available.


## 0.52.0 (2026-09-16)


### Features

- Add identity propagation (OAuth broker, vault, JWT verifier) so actions can run as the triggering user.


## 0.51.4 (2026-09-15)


### Improvements

- Added incremental sync observability with Prometheus metrics and structured logs for run health, cursor lag, and kind duration


## 0.51.3 (2026-09-14)


### Improvements

- Redis live-events stream consumption no longer requires the LIVE_EVENTS_REDIS_STREAM_ENABLED organization feature flag and is disabled for blocked organizations instead.


## 0.51.2 (2026-09-10)


### Bug Fixes

- Cancel in-flight polling resyncs when a newer resync request arrives, without blocking the polling loop


## 0.51.1 (2026-09-07)


### Bug Fixes

- Fix workflow node run status labels to use the object shape Port expects


## 0.51.0 (2026-09-06)


### Features

- Added status label support to run logs and status updates for both action runs and workflow node runs, so integration actions can report which lifecycle stage a run is in


## 0.50.11 (2026-09-06)


### Improvements

- Use cached port app config for live events to reduce port-api load between TTL refreshes.


## 0.50.10 (2026-09-06)


### Features

- Add ProbeContext.setup_unscoped_checks to register one unscoped check per available kind


## 0.50.9 (2026-09-02)


### Bug Fixes

- Log oversized "Event Added To Queue" webhook payloads as a single base64 field so nested JSON is not flattened into too many log attributes


## 0.50.8 (2026-09-02)


### Features

- Probe discovers supported resource kinds from the integration PortAppConfig


## 0.50.7 (2026-09-01)


### Features

- Add async Port probe reporter that sends incremental probe health results to Port during probe runs


## 0.50.6 (2026-09-01)


### Features

- Add on_probe decorator, run_probe entry point, and ocean probe CLI with kind filtering and validation


## 0.50.5 (2026-08-31)


### Improvements

- Readiness probe returns 503 until Ocean finishes startup, enabling faster Kubernetes rollouts with lower initialDelaySeconds.


## 0.50.4 (2026-08-30)


### Features

- Allow individual HTTP requests to opt out of retries via the skip_retry request extension (#74233718)


## 0.50.3 (2026-08-30)


### Features

- Add probe context, config, and result models for integration probing


## 0.50.2 (2026-08-27)


### Features

- Add get_spec_kinds utility to read resource kinds from an integration spec file


## 0.50.1 (2026-08-26)


### Bug Fixes

- Normalize selector hashing behavior.


## 0.50.0 (2026-08-26)


### Improvements

- Converted IntegrationEventsCallbacks from TypedDict to dataclass for easier IDE tracing.
  Breaking (internal): custom integrations that mutate `integration.event_strategy` as a dict
  (e.g. `event_strategy["resync"][kind]`) must use attribute access instead
  (e.g. `event_strategy.resync[kind]`); `@ocean.on_resync()` and other registration APIs are unchanged.


## 0.49.1 (2026-08-24)


### Improvements

- Added `throttle_batch_operation` util for running multiple async callables with bounded concurrency.


## 0.49.0 (2026-08-24)


### Improvements

- Migrate Ocean core settings models from Pydantic v1 to v2, keeping integration config as a JSON-mode dict of primitives.


## 0.48.13 (2026-08-24)


### Bug Fixes

- Fix HTTPStatusError unpickling failure in Loguru async queue by converting to safe serializable format


## 0.48.12 (2026-08-18)


### Bug Fixes

- Start Redis live-events consumer groups from the beginning of the stream when the stream already exists, so messages published before the group was created are no longer skipped.


## 0.48.11 (2026-08-18)


### Bug Fixes

- Fixed failed-entity dependency sorting when entities use search identifiers or search relations.


## 0.48.10 (2026-08-17)


### Improvements

- Enable PortAppConfig field metadata and kind-discriminator checks at class definition time.


## 0.48.9 (2026-08-17)


### Improvements

- Rename the Redis PEL requeue worker to Redis stream maintenance worker to reflect PEL reclaim and idle consumer cleanup.


## 0.48.8 (2026-08-16)


### Bug Fixes

- Use Lua scripts for atomic Redis stream ack and PEL requeue operations so they work correctly with Redis Cluster, where redis-py transactional pipelines are not supported.


## 0.48.7 (2026-08-13)


### Improvements

- Redis stream consumer now deletes entries after acking in a transactional pipeline (`XACK`, `XDEL`). Default stream TTL is now one month and is applied only when the consumer creates the stream via MKSTREAM.


## 0.48.6 (2026-08-13)


### Improvements

- Updated the internal auth file to use Pydantic v2 for its models.


## 0.48.5 (2026-08-11)


### Improvements

- Log explicit Redis connection failures at startup and retry the initial connection with exponential backoff.


## 0.48.4 (2026-08-11)


### Improvements

- Treat `HTTP 408 Request Timeout` as a default retryable status code in `RetryConfig`.


## 0.48.3 (2026-08-11)


### Improvements

- Live event timestamp logs (`Event Added To Queue`, `Event Started Processing`, etc.) now bind `trace_id` at the top level of log `extra` instead of nesting it under `extra.extra`.


## 0.48.2 (2026-08-10)


### Bug Fixes

- Load `port_app_config` into the action-run event context (same as live events), so nested or inherited event contexts no longer raise `Port app config is not set`.


## 0.48.1 (2026-08-10)


### Improvements

- Add Redis stream consumer logs when a message is received and before dispatch, including `redis_event_id`, `queued_at`, `trace_id`, and consume latency (`time_until_consumed_ms`). Redis stream `eventId` is used as the webhook `trace_id`.


## 0.48.0 (2026-08-10)


### Improvements

- Added retry lifecycle hooks that run after retry sleep and before retry send, enabling integrations to refresh request state immediately before retrying.


## 0.47.10 (2026-08-09)


### Improvements

- Support for either YAML or JSON for spec files.


## 0.47.9 (2026-08-09)


### Improvements

- Reduce monitor log noise by downgrading response size recording logs to debug level.


## 0.47.8 (2026-08-09)


### Improvements

- Add `AWS_V3_LIVE_EVENTS_ENABLED` integration feature flag.


## 0.47.7 (2026-08-05)


### Improvements

- Default `processing_mode` to `dsp` and `lakehouse_enabled` to `true`. DSP still only activates when the required org feature flags are present; otherwise Ocean falls back to `ocean-core`.


## 0.47.6 (2026-08-04)


### Improvements

- Reconcile `incrementalSyncEnabled` with Port during integration initialization when the configured value diverges from Port.
- Add `incrementalSyncEnabled` support to integration create and patch API calls in `IntegrationClientMixin`.
- Restrict `incremental_sync_interval` to allowed values of 15, 30, or 60 minutes.


## 0.47.5 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.47.4 (2026-08-03)


### Bug Fixes

- Do not abort DSP resyncs when Lakehouse returns `count: 0` on an idempotent raw-data write retry; abort only when Lakehouse reports an explicit `resync_stale` error (HTTP 409).


## 0.47.3 (2026-08-03)


### Improvements

- Installed pydantic settings in order to enable progress in pydantic v2 migration.


## 0.47.2 (2026-07-30)


### Improvements

- Upgraded `redis` to `^6.1.0` and auto-detect Redis Cluster connections for live events stream consumption.


## 0.47.1 (2026-07-29)


### Bug Fixes

- Propagate webhook client disconnects instead of silently acknowledging events that were never queued.


## 0.47.0 (2026-07-29)


### Deprecations

- Removed `OCEAN__PROCESS_EXECUTION_MODE` configuration. Ocean always runs in single_process mode. Setting the env var logs a warning and is ignored. Removed subprocess-based resync execution and Prometheus multiprocess metrics collection.


## 0.46.6 (2026-07-29)


### Bug Fixes

- Moved `clear_sync_context` from `sync_raw_all` finalizer into `update_after_resync` so the runtime terminal metric is sent with the correct `eventId` before it is cleared. Previously the `eventId` was wiped before `update_after_resync` ran, causing integ-service's stale-heartbeat abort consumer to miss the terminal runtime metric and incorrectly abort completed syncs.


## 0.46.5 (2026-07-28)


### Bug Fixes

- Call patch config rather than full patch integration route when setting up a default origin integration in order to avoid double resync.


## 0.46.4 (2026-07-27)


### Bug Fixes

- Updated external abort handling so lifecycle/lakehouse aborts cancel only the current resync work.


## 0.46.3 (2026-07-27)


### Bug Fixes

- Remove `HTTP 400 Bad Request` from the default retry status codes. These are rather non-transient client errors and should fail immediately. Integrations that need 400 retries can opt in via `additional_retry_status_codes` in their `RetryConfig`.


## 0.46.2 (2026-07-26)


### Features

- Wire DSP lifecycle events and sync metrics for incremental resyncs: set the metrics event ID, emit kind-level started/finished/failed notifications, pass `sync_type` and `kind_identifiers` on resync started, and clear metrics sync context when the run completes.


## 0.46.1 (2026-07-23)


### Bug Fixes

- Wrap `get_raw_result_on_integration_sync_resource_config` in an event context (default `RESYNC`, optional `event_type` for `INCREMENTAL_RESYNC`) so integration sync tests work after incremental sync started reading `event.event_type` in `_get_resource_raw_results`.


## 0.46.0 (2026-07-23)


### Features

- Added incremental sync infrastructure: cursor store, server-side and client-side strategies, `on_incremental_resync` handlers, and `incremental_sync_enabled` / `incremental_sync_interval` settings so integrations can sync only changes since the last cursor.


## 0.45.10 (2026-07-22)


### Bug Fixes

- Removed misleading `Event Added To Queue` log from the Redis stream consumer; queue latency is already reported via `time_until_consumed_ms` in the Redis stream processed log.


## 0.45.9 (2026-07-22)


### Features

- Added `port_ocean.utils.relative_time` helpers (`days_ago`, `months_ago`, `to_rfc3339`) for integration lookback selectors.


## 0.45.8 (2026-07-21)


### Improvements

- Pass integration-run context to action-executor rate-limit checks.


## 0.45.7 (2026-07-21)


### Improvements

- Report integration mapping on DSP resync started lifecycle notifications so DSP can use the config Ocean loaded without fetching from port-api.


## 0.45.6 (2026-07-21)


### Improvements

- Added `disable_ip_outbound_blocker` integration setting to disable outbound HTTP IP blocking. Defaults to false on SaaS runtimes and true on on-prem, preserving existing behavior.


## 0.45.5 (2026-07-20)


### Improvements

- Log an error when `report_run_completed` is called with `success=False`, including the run ID for easier failure debugging.


## 0.45.4 (2026-07-19)


### Vulnerabilities

- Fixed alot of vulnerabilities in the ocean-core dependencies.


## 0.45.3 (2026-07-16)


### Bug Fixes

- Added in memory temporary caching for fetching blueprints. Cached blueprints are cleared when a resync is triggered/finished, and the cache has a default TTL of two minutes.


## 0.45.2 (2026-07-16)


### Improvements

- Reduced datasource-entities reconciliation page size to 5,000 to lower per-request payload and memory usage


## 0.45.1 (2026-07-16)


### Bug Fixes

- Fixed missing DSP KIND lifecycle notifications in multi-process mode by passing the parent resync id into kind subprocesses


## 0.45.0 (2026-07-15)


### Improvements

- Updated entity reconciliation to use bulk delete API


## 0.44.14 (2026-07-15)


### Improvements

- Added `OCEAN__LIVE_EVENTS__IS_REDIS_STREAM_CONSUMER_ENABLED` (default `false`) as an integration-level opt-in for Redis live-events stream consumption, in addition to the `LIVE_EVENTS_REDIS_STREAM_ENABLED` organization feature flag.


## 0.44.13 (2026-07-13)


### Improvements

- Added structured context (`status_code`, `method`, `url`, `reason`, `trace_id`) to Port API error logs to make failed requests easier to debug.


## 0.44.12 (2026-07-14)


### Improvements

- Fail unregistered Ocean integration runs immediately by acknowledging and reporting them as failed instead of skipping them until the claim visibility timeout expires.


## 0.44.11 (2026-07-13)


### Bug Fixes

- Fixed missing `links` field in `WorkflowNodeRun` patch on run start, so the GitHub Actions run URL now appears as a clickable link on workflow node runs in the Port UI.


## 0.44.10 (2026-07-12)


### Improvements

- Refactored `LifecycleClient` to delegate lifecycle API POST requests to a dedicated `lifecycle_http_client` instead of inheriting HTTP transport behavior, improving separation of concerns and testability.

### Bug Fixes

- Fixed lifecycle HTTP client proxy resolution to return a context-bound client per access, preventing stale proxy reuse across different event loops.
- Extended HTTP client context cleanup to include DSP lifecycle clients and aligned related tests, fixing flaky lifecycle/sync-raw test behavior.


## 0.44.9 (2026-07-09)


### Bug Fixes

- Fixed lakehouse raw-data batch serialization when buffered items contain datetime values by applying `make_json_compatible` in `post_integration_raw_data_batch()` before HTTP JSON encoding.


## 0.44.7 (2026-07-08)


### Improvements

- Renamed the `entityDeletionThreshold` port-app-config field title and description to "Allow entity deletion" so the Advanced Config mapping UI can present it as an on/off toggle.


## 0.44.6 (2026-07-08)


### Improvements

- Improved action processor fairness: each claim-pending poll now considers both action runs and workflow node runs in the same cycle (instead of alternating), preventing one run type from waiting up to twice the poll interval while the other is claimed.
- Added per-action-type buffer limits in the execution manager. When a run type fills its share of the queue, it is temporarily excluded from claim-pending so high-volume actions cannot starve other action types.
- Added descriptions and validation bounds to `ActionsProcessorSettings` (`runs_buffer_high_watermark`, `visibility_timeout_ms`, `poll_check_interval_seconds`, `workers_count`).

### Bug Fixes

- Fixed `task_done() called too many times` when a worker timed out on an empty queue by only calling `commit()` after a run was successfully dequeued.


## 0.44.5 (2026-06-30)


### Improvements

- Added Redis stream consumer observability: logs now include `stream_key`, `time_until_consumed_ms` (queue-to-consume latency from `queuedAt`), and `time_until_acked_ms` (queue-to-ack latency) for each message.


## 0.44.4 (2026-06-28)


### Improvements

- Added a Redis PEL requeue worker (enabled by default, disable with `OCEAN__LIVE_EVENTS__REDIS__PEL_REQUEUE_WORKER_ENABLED=false`) that reclaims stuck pending stream messages and re-enqueues them for reprocessing. All pods scan concurrently, `XAUTOCLAIM` ensures only one pod claims each message.


## 0.44.3 (2026-06-28)


### Improvements

- Added Redis stream consumption for live events when the `LIVE_EVENTS_REDIS_STREAM_ENABLED` organization feature flag is enabled. Integrations can consume webhook events directly from a Redis stream instead of the local HTTP queue.
- Introduced `AbstractLiveEventsConsumer` and `LiveEventsConsumerType` so live-events transport backends are selected via typed configuration, following the same pattern as event listeners.
- Added `OCEAN__LIVE_EVENTS__REDIS__*` settings for Redis connection, TLS, and stream read tuning (`block_ms`, `read_count`).


## 0.44.2 (2026-06-25)


### Improvements

- Skip action webhook results (no mapped resource) during live-events catalog sync and lakehouse export, so integrations no longer need custom `sync_raw_results` filtering.
- Added `ActionExecutionError` so integration executors can fail expected action runs with a clean user-facing message, logged without a stack trace.

### Bug Fixes

- Preserve workflow node run `output` when reporting completion or failure, so Port no longer overwrites integration-set values (e.g. `workflowRunUrl`) with `{}`.


## 0.44.1 (2026-06-25)


### Improvements

- Polling event listener now triggers resyncs only on startup (when `resync_on_start` is enabled) and explicit integration resync requests, instead of on any integration document `updatedAt` change.


## 0.44.0 (2026-06-25)


### Bug Fixes

- Update pydantic to v2


## 0.43.19 (2026-06-22)


### Bug Fixes

- Fix integration test harness import integration file multiple times by caching the integration class.


## 0.43.18 (2026-06-15)


### Improvements

- Added `selectorHash` to lakehouse raw-data metadata payloads. The value is computed from each resource selector query using trimmed-query SHA-256 (`selector.query.trim()`), and omitted when the selector query is empty.


## 0.43.17 (2026-06-11)


### Improvements

- Allow `cache_coroutine_result` to accept additional cache only keys in order to enrich the hashed cache key without injecting extra data into the function call


## 0.43.16 (2026-06-09)


### Bug Fixes

- Fixed action execution error logs failing to ship to Port when the execution manager passed raw `Exception` objects in log extra fields (not JSON serializable). All execution manager error handlers now use `logger.exception(..., error=str(e))` so failed run errors and tracebacks appear in the integration event log.


## 0.43.15 (2026-06-03)


### Bug Fixes

- `LakehouseBuffer.flush()` is now best-effort in ocean-core (non-DSP) mode: transport errors such as `ConnectError` are logged as warnings and the buffer is discarded, allowing the resync to continue and entities to be upserted via the standard ocean-core path. In DSP mode (where the lake write is the only data-delivery path) flush failures remain fatal. This fixes an issue where a self-hosted integration that cannot reach the lakehouse ingest endpoint would crash its processing subprocess and leave the affected kind stuck at `syncing` indefinitely.
- `_process_resource` now catches unexpected exceptions from `_register_in_batches` and reports the kind as `failed` via `report_kind_sync_metrics` before the subprocess exits. Previously any unhandled exception would crash the subprocess silently and leave the kind status stuck at `syncing` until the server-side stale-heartbeat timeout (~10 min).


## 0.43.14 (2026-06-03)


### Improvements

- Added a count-based flush condition to the lakehouse buffer: the buffer now flushes automatically when the number of buffered items reaches `lakehouse_buffer_max_count` (default: 50). The threshold is configurable via the `OCEAN__LAKEHOUSE_BUFFER_MAX_COUNT` environment variable.


## 0.43.13 (2026-06-03)


### Improvements

- Polling event listener: always poll the integration resync-request endpoint when the integration document's `updatedAt` is unchanged (removed organization feature flag `OCEAN_POLLING_INTEGRATION_RESYNC_REQUESTS_ENABLED`).


## 0.43.12 (2026-06-02)


### Bug Fixes

- Mark DSP mode active logs with `local_only` so they are not shipped to the integration event log.


## 0.43.11 (2026-06-01)


### Bug Fixes

- Added `local_only` log routing: logs marked with `logger.bind(local_only=True)` are written to stdout only and never shipped to the integration Event log ingest.


## 0.43.10 (2026-06-01)


### Improvements

- Skip reporting integration sync metrics to Port when DSP mode is enabled, since transform/load/reconciliation is handled externally.


## 0.43.9 (2026-05-31)


### Improvements

- Patch processing mode integration on initialize


## 0.43.8 (2026-05-31)


### Improvements

- Added `exportEnvVariables` to port-app-config selectors so integrations can include explicitly requested environment variable values as `environment_data` on each lakehouse bulk payload for DSP processing.


## 0.43.7 (2026-05-31)


### Bug Fixes

- Remove ingest_url from the configuration


## 0.43.6 (2026-05-31)


### Bug Fixes

- Fixed Port API 401 handling during resync: refresh the access token and apply it to the retried request when Port rejects an expired JWT before the local cache marks it expired.


## 0.43.5 (2026-05-29)


### Bug Fixes

- Fixed DSP lifecycle URL: derive ingest host Port API.


## 0.43.4 (2026-05-29)


### Bug Fixes

- Fixed DSP lifecycle URL: derive ingest host from `OCEAN__PORT__BASE_URL` (EU/US static map) at construction time. Removes the runtime Port API fetch introduced in 0.43.3 and the resulting 404 on `/v1/lifecycle` paths.


## 0.43.3 (2026-05-27)


### Improvements

- Dynamically infer the ingest_url


## 0.43.2 (2026-05-27)


### Bug Fixes

- Fixed resync reconciliation to fetch datasource entities before the resync start time using the datasource pagination endpoint.


## 0.43.1 (2026-05-26)


### Improvements

- Added earlywarning.io to the trusted subdomains list in the IP blocker to fix hostname rewriting for hosted custom integrations


## 0.43.0 (2026-05-25)


### Improvements

- Added SSL verification settings to Ocean core and integrations
  - New config: `ssl.port` and `ssl.third_party`, each with `verify` (bool) and `x509.strict` (bool).
  - New helpers: `resolve_verify_param()`, `create_third_party_http_client()`.
  - Wired into Port API client, shared `http_async_client`.
  - Startup warnings when non-default SSL settings are used.


## 0.42.11 (2026-05-25)


### Improvements

-  Lifecycle use backoff and handling exception


## 0.42.10 (2026-05-25)


### Improvements

- Added a shared async iterator utility for streaming independent iterators while deferring failures until surviving iterators finish.


## 0.42.9 (2026-05-24)


### Bug Fixes

- Fixed polling resync-request detection so stale manual resync requests are not replayed after the first regular polling resync.


## 0.42.8 (2026-05-21)


### Improvements

- Added missing values to lifecycle API


## 0.42.7 (2026-05-19)


### Features

- Remove lifecycle url from settings


## 0.42.6 (2026-05-19)


### Features

- Send all granularities to lifecycle-api


## 0.42.5 (2026-05-19)


### Features

- Kafka event listener: while consuming the legacy `{org_id}.change.log` topic, also process manual resync request messages (`action: RESYNC` with matching `context.integrationId`) in addition to integration changelog events.


## 0.42.4 (2026-05-17)


### Features

- Polling event listener: when the organization feature flag `OCEAN_POLLING_INTEGRATION_RESYNC_REQUESTS_ENABLED` is present, Ocean polls the integration resync-request endpoint when the integration document’s `updatedAt` is unchanged, and runs a resync when the request’s `updatedAt` is newer than the last stored watermark.


## 0.42.3 (2026-05-17)


### Bug Fixes

- Fix raw data dispatching with items to parse.


## 0.42.2 (2026-05-17)


### Improvements

- Fixed outbound requests to Code Rabbit dropping hostname-based routing by adding coderabbit.ai to the trusted subdomains list in the IP blocker


## 0.42.1 (2026-05-14)


### Improvements

- Added lifecycle client and shutdown aborted notifications.


## 0.42.0 (2026-05-13)


### Vulnerabilities

- Fixed vulnerabilities for Ocean core and docs


## 0.41.9 (2026-05-13)


### Improvements

- Fixed outbound requests to SentinelOne and Anthropic dropping hostname-based routing by adding sentinelone.net to the trusted subdomains list in the IP blocker


## 0.41.8 (2026-05-12)


### Improvements

- Kafka event listener: when the organization feature flag `OCEAN_KAFKA_INTEGRATION_RESYNC_REQUESTS_TOPIC_ENABLED` is enabled, the consumer subscribes to `{org_id}.integration.resync.requests` instead of `{org_id}.change.log`. If feature flags cannot be fetched, behavior falls back to the change log topic.


## 0.41.7 (2026-05-07)


### Improvements

- Serialize Port app config mappings to JSON-safe types in resync logs.


## 0.41.6 (2026-04-30)


### Improvements

- When using the polling event listener, requests to Port to fetch the current integration now include `oceanCoreVersion` and `isPolling=true` query parameters. Other callers of the same API are unchanged.


## 0.41.5 (2026-04-27)


### Bug Fixes

- Fixed raw examples ingestion for resources using `itemsToParse`: examples are now sent from the original extracted payload before `itemsToParse` expansion/top-level transform, so arrays and parent fields are preserved in Port examples.


## 0.41.4 (2026-04-23)


### Bug Fixes

- Fixed the `once` event listener on non-SaaS runtimes so that when a resync fails, integration resync state and sync metrics are reported as failed instead of incorrectly completed.


## 0.41.3 (2026-04-22)


### Bug Fixes

- Add support for path prefix in health routes


## 0.41.2 (2026-04-21)


### Bug Fixes

- Ocean CLI would now be able to create private integrations with working docker file (all the required scripts are now added to the scaffold)


## 0.41.1 (2026-04-20)


### Bug Fixes

- Fixed integration tests to run single process as default to avoid issues with multiprocessing.


## 0.41.0 (2026-04-20)


### Improvements

- Implemented health routes for liveness and readiness to deprecate the current /docs usage


## 0.40.7 (2026-04-15)


### Improvements

- Port app config JSON Schema export (`port-app-config` CLI JSON output) now sets `additionalProperties: false` on selector definitions by patching the exported schema in the CLI, so exported schemas reject unknown selector fields without changing runtime integration models.


## 0.40.6 (2026-04-15)


### Improvements

- Send event_type and resync_start_time to Lakehouse API for better event tracking and audit trail.


## 0.40.5 (2026-04-09)


### Features

- Integration lakehouse raw-data POST now includes `resourceIndex`; resync and live events passes the resource list index.


## 0.40.4 (2026-04-09)


### Improvements

- When loading an external OAuth access token from a file fails, the debug log now includes the underlying exception for easier troubleshooting.


## 0.40.3 (2026-04-07)


### Improvements

- Enhanced logging to provide clearer and more detailed insights into OAUTH processes


## 0.40.2 (2026-03-31)


### Features

- Metrics heartbeat: while a sync has an active metrics `eventId`, Ocean periodically `PUT`s to the ingest URL `/heartbeat` so Port can track live sync progress. Configurable via `status_heartbeat_interval_seconds` (default 10).


## 0.40.1 (2026-04-06)


### Bug Fixes

- Added `User-Agent` configuration for the Port's `/auth/access_token` route


## 0.40.0 (2026-04-06)


### Bug Fixes

- Fixed retry behavior for chunked/unknown-length HTTP responses where a transient `httpx.RemoteProtocolError` could occur during body reads (e.g. “incomplete chunked read”) outside the retry loop, aborting resync instead of retrying. Added unit test coverage for this scenario.


## 0.39.1 (2026-04-05)


### Bug Fixes

- Fixed `UnboundLocalError` in `event_context` when `EmptyPortAppConfigError` is raised: `success` is now set in that handler so the `finally` block can log “Event finished” without masking the original error.


## 0.39.0 (2026-04-05)


### Improvements

- Normalize JQ input data to JSON-compatible types only when needed (fallback on “not JSON serializable” errors), preventing transform failures from `date`/`datetime` values.


## 0.38.27 (2026-03-30)


### Improvements

- Updated GH token used in CI


## 0.38.26 (2026-03-25)


### Improvements

- Migrated GHCR authentication across all CI workflows to use the org-level `PORT_MACHINE_USER_GITHUB_TOKEN` secret instead of `DOCKER_MACHINE_TOKEN`


## 0.38.25 (2026-03-26)


### Bug Fixes

- Added `x-ratelimit-reset` to the list of retry-after headers checked by the Port HTTP transport, so that when Ocean receives a 429 from the Port API it waits until the rate-limit window resets instead of falling back to exponential backoff


## 0.38.24 (2026-03-25)


### Improvements

- Enforced strict boundaries for entity_deletion_threshold, allowing only values between 0 and 1


## 0.38.23 (2026-03-24)


### Improvements

- Revised descriptions for port-app-config root flags


## 0.38.22 (2026-03-19)


### Features

- Traceable webhook retrieval: log incoming webhooks with base64-encoded payload and trace_id for debugging.


## 0.38.21 (2026-03-19)


### Features

- Added /isHealth route to ocean core


## 0.38.20 (2026-03-17)


### Features

- Added `originalWebhook` to lakehouse live events: the raw webhook payload is deep-copied before processing and included in `kafkaMetadata` when sending live event data to the lakehouse, ensuring the original inbound payload is preserved regardless of any mutations during processing.


## 0.38.19 (2026-03-16)


### Bug Fixes

- Fixed overall sync status being stuck as `Syncing` instead of `Failed` when a resync fails during the transform phase of a specific kind. Initialized `__runtime__` and `__reconciliation__` success metrics to `0` before processing begins so their documents exist in the DB when `handle_resync_abortion` is triggered. Moved `metric_resource_context` and `resource_context` stacks `pop()` into `finally` blocks to guarantee context cleanup on error, preventing stale kind context from being used in subsequent metric updates.


## 0.38.18 (2026-03-16)


### Improvements

- UI schema normalization: single-schema `allOf` is now flattened into the parent object when generating port-app-config UI schema.
- Release workflow: upload integration `.port/examples/` to the registry bucket.


## 0.38.17 (2026-03-16)


### Improvements

- Added integration tests infrastructure for resync process


## 0.38.16 (2026-03-15)


### Improvements

- Added `eventType` and `resyncId` (when applicable) to Port API requests for entity-related operations.


## 0.38.15 (2026-03-15)


### Improvements

- Add type:live_event in body to signify live_event ingested data in lakehouse


## 0.38.14 (2026-03-15)


### Improvements

- Added `resolve_included_file_path` in `port_ocean.core.utils.included_files` for resolving configured includedFiles paths to repo-relative paths. Integrations can use this shared utility instead of duplicating the logic.
- Added `repo_branch_matches` in `port_ocean.core.utils.included_files` for matching repo/branch against selector repos mapping (supports explicit branch, `None` for default branch, and `"default"` literal). Uses `RepoBranchMappingLike` protocol so any integration mapping type works.


## 0.38.13 (2026-03-15)


### Improvements

- Added progress logs in the reconciliation phase: logs are now emitted before fetching current entity state from Port and before the delete diff, showing counts of entities at Port, synced, and to be deleted.
- Added `success` metric initialization for the reconciliation `syncing` state, ensuring `syncKindsMetrics` won't be stuck on pending state until completion.
- Changed reconciliation completed/failed metric reporting to use PUT (update existing document) instead of POST (create new document), so the syncing document is updated in-place rather than creating a duplicate.


## 0.38.12 (2026-03-10)


### Improvements

- Improved logging observability for JQ entity mapping failures: structured context fields (field, pattern, error) are now included in search failure logs, and stack traces are no longer embedded in log messages.


## 0.38.11 (2026-03-11)


### Improvements

- Added support for items to parse in live events context


## 0.38.10 (2026-03-10)


### Improvements

- Added `externalRunId` support for workflow node runs.


## 0.38.9 (2026-03-09)


### Improvements

- Added webhook events to lakehouse integration: webhook raw data (both upserted and deleted) is now sent to lakehouse API with operation metadata (UPSERT/DELETE) before transformation, mirroring the existing resync flow for complete audit trail and data replay capabilities.


## 0.38.8 (2026-03-09)


### Bug Fixes

- Resolved an infinite pagination loop caused by `handle_items_to_parse` mutating the original batch list via `.pop(0)`. The function now iterates without mutation, so integration generators retain their yielded
  list for pagination decisions.


## 0.38.7 (2026-03-08)


### Improvements

- Update post URL for lake in order to standartize them


## 0.38.6 (2026-03-03)


### Bug Fixes

- Fixed race condition between live events and resync reconciliation: entities created or updated by live events during a running resync are no longer incorrectly deleted. Reconciliation now fetches entities from Port with an `updatedAt` filter (not after resync start time) so only entities that existed before the resync are considered for deletion.
- JQ entity processor sync (`jq_entity_processor_sync`): `_search` now uses `next(iter(it), None)` instead of `.first()` for robust iteration over jq results, and search failures are logged as warnings with structured fields (`pattern`, `error`) instead of full error logs.


## 0.38.5 (2026-03-03)


### Improvements

- Added structured `etl_phase` log context (`extract`, `transform`, `load`, `reconciliation`) across the resync pipeline for better observability
- Consolidated `resource_kind` in both sync raw and entity processor log context.
- Removed dead no-op `logger.contextualize` call in `_collect_resync_functions`


## 0.38.4 (2026-03-02)


### Improvements

- Changed Saas integration to use single process.


## 0.38.3 (2026-03-01)


### Improvements

- Make caching decorators concurrency safe


## 0.38.2 (2026-03-01)


### Improvements

- Handled SSRF and DNS rebinding attacks


## 0.38.1 (2026-02-26)


### Improvements

- Updated workflow node run logs API


## 0.38.0 (2026-02-26)


### Improvements

- Updated retry transport to use async methods for before_retry and after_retry


## 0.37.3 (2026-02-24)


### Improvements

- Removed traceback from exception log messages to reduce log noise


## 0.37.2 (2026-02-22)


### Bug Fixes

- Extended read-only filesystem support to work with arbitrary UID and GID combinations.


## 0.37.1 (2026-02-22)


### Bug Fixes

Fixed advanced config structure in ui schema generation


## 0.37.0 (2026-02-22)


### Improvements

- Release workflow now uploads integration specs to versioned S3 paths (`integration/version/spec.json`) and uploads port-app-config and UI schemas to S3 per integration version (generated via `ocean port-app-config schema` in release)


## 0.36.1 (2026-02-18)


### Bug Fixes

- Port's Workflows logs endpoints changes


## 0.36.0 (2026-02-17)


### Improvements

- Added `port-app-config schema` and `port-app-config list-kinds` CLI commands to expose integration resource kinds and selectors, with schema validation ensuring kind uniqueness across the resources union


## 0.35.8 (2026-02-17)


### Bug Fixes

Add `ignore_retry_after_status_codes` to the retry configuration to force exponential backoff for specified status codes.


## 0.35.7 (2026-02-15)


### Vulnerabilities

- Fixed vulnerabilities in
  - Ocean core:
    - urllib3 (2.6.0 -> 2.6.3)
    - cryptography (44.0.3 -> 46.0.5)
    - psutil (7.0.0 -> 7.2.1)
    - charset-normalizer (3.4.3 -> 3.4.4)
    - arrow (1.3.0 -> 1.4.0)
  - Ocean docs:
    - webpack
    - lodash-es
    - qs
    - lodash
    - undici


## 0.35.6 (2026-02-15)


### Features

- Added support for workflow node runs in addition to action runs in ExecutionManager. Integrations can poll and execute both via unified run API.


## 0.35.5 (2026-02-12)


### Bug Fixes

- Fixed integration mapping not being initialized when integration already exists prior to ocean run


## 0.35.4 (2026-02-02)


### Bug Fixes

- Fixed mask_object mutating original data in place, which caused entity properties to contain [REDACTED] values when examples were sent before entity transformation.


## 0.35.3 (2026-02-02)


### Improvements

- Save resources initialization state of integration


## 0.35.2 (2026-02-01)


### Improvements

- Block integration initialization without version and support new pyproject.toml structure.


## 0.35.1 (2026-02-01)


### Improvements

- Enhance sync metrics with installation type and execution mode


## 0.35.0 (2026-01-28)


### Improvements

- Hardend dockerfile security


## 0.34.0 (2026-01-28)


### Improvements

- Added an optional environment variable to allow adding prefix to the routes registered by for webhooks and metrics


## 0.33.1 (2026-01-27)


### Bug Fixes

- Start monitoring in each process seperatly.


## 0.33.0 (2026-01-27)


### Improvements

- Allowing Empty setup mode which make integraion be created without any resources


## 0.32.17 (2026-01-25)


### Bug Fixes

- Fixed Bug: for kindIdentifier with index > 10 like  "name-12", kindIndex was 2 instead of 12 because only the last character was used. Parse the segment after the final "-" as the index (e.g. "name-12" → 12, "project-0" → 0).


## 0.32.16 (2026-01-21)


### Bug Fixes

- Fix retry sleep calculation for rate-limit reset headers by treating large numeric retry values as UNIX epoch timestamps and using response headers when computing retry delays.


## 0.32.15 (2026-01-21)


### Bug Fixes

- Handle webhook event not supported exception and log it as a warning


## 0.32.14 (2026-01-20)


### Bug Fixes

- Add export of system and request metrics


## 0.32.13 (2026-01-15)


### Bug Fixes

- Revert Add export of system and request metrics


## 0.32.12 (2026-01-15)


### Vulnerabilities

- Fix urllib3 vulnerability

### Bug Fixes

- Format response when logging error
- Prevent Lakehouse from breaking the regular integration behavior on error from port

### Improvements

- Add export of system and request metrics


## 0.32.11 (2026-01-14)


### Bug Fixes

- Added except clause to catch random errors


## 0.32.10 (2026-01-11)


### Bug Fixes

- Unset prometheous dir so db file wont be created.


## 0.32.9 (2025-12-24)


### Improvements

- Added `BaseConfigChangeWebhookProcessor` base class for config change webhooks, exposing a `trigger_resync` hook that performs a full `ocean.sync_raw_all()` resync for the integration.


## 0.32.8 (2025-12-23)


### Bug Fixes

- Remove setup instruction for .env.example copying from CLI flow


## 0.32.7 (2025-12-22)


### Bug Fixes

- Update the pool to be used as context so its closed propely.
- Update loop to accumulate batches over multiple objects.
- Update jq processor sync to use cache that is local to it's process.


## 0.32.6 (2025-12-21)


### Bug Fixes

- Fix .env.example coockiecutter generation to conceal Port secrets


## 0.32.5 (2025-12-18)


### Bug Fixes

- Update compare entities with port to use async generator and compare entities incrementaly.
- Update delete diff to use maps for comparing.
- When deleteing entities batch by 1k.


## 0.32.4 (2025-12-16)


### Bug Fixes

- Update the core to handle jq calculations without a loop, the search functions that need to be executed by the
  overwriten function will execute in the event loop.
 that we can merge them.


## 0.32.3 (2025-12-15)


### Bug Fixes

- Fixed an issue where starting with POLLING and changing to KAFKA event listener would cause the integration to not receive messages


## 0.32.2 (2025-12-14)


### Bug Fixes

- Increase timeout
- Clear http context.
- Fix posix path error when sending logs.


## 0.32.1 (2025-12-10)


### Bug Fixes

- handle overwrite of `_search` with process pool


## 0.32.0 (2025-12-09)


### Improvements

- Add multiprocessing
- Memory optimizations


## 0.31.7 (2025-12-09)


### Improvements

- Added log on partial bulk upsert failures
- Updated react & react-dom versions


## 0.31.6 (2025-12-09)


### Improvements

- Ocean core: Bumped minimum requirements for werkzeug & urllib3


## 0.31.5 (2025-12-08)


### Improvements

- Change the example sending logic, so instead of collecting the
examples in a class after a successful transformation, always send the
examples ahead of each JQ transformation


## 0.31.4 (2025-12-08)


### Improvements

- Add flag `itemsToParseTopLevelTransform` to control the top level payload form.


## 0.31.3 (2025-12-08)


### Bug Fixes

- fix webhook processor crashing when entity identifier is a dictionary


## 0.31.2 (2025-12-07)


### Vulnerabilities

- Ocean core: Fixed werkzeug & urllib3 vulnerabilities
- Ocean docs: docusaurus, glob, js-yaml & node-forge


## 0.31.1 (2025-12-04)


### Bug Fixes

- Fixed logger.exception() call in execution manager to properly capture exceptions without interfering with automatic exception capture


## 0.31.0 (2025-12-03)


### Improvements

- Remove multi-threading from ocean core.


## 0.30.7 (2025-12-03)


### Improvements

- Make mapping errors have error log instead of info


## 0.30.6 (2025-11-27)


### Improvements

- `cache_iterator_result` preserves the chunks that got inserted.


## 0.30.5 (2025-11-27)


### Bug Fixes

-  Fix delete target logic for complex items_to_parse jq expressions
-  Fix items_to_parse with yield_items_to_parse enabled item construction


## 0.30.4 (2025-11-26)


### Improvements

- Updated upsert (load) metrics to be calculated directly from response
- Updated log on duplicate count


## 0.30.3 (2025-11-25)


### Improvements

-  Add StreamingWrapper to core


## 0.30.2 (2025-11-24)


### Improvements

- Fixed NOT recreating blueprints if they exist under different name


## 0.30.1 (2025-11-23)


### Improvements

- Add support to use '' in jq filters


## 0.30.0 (2025-11-23)


### Improvements

- Expose actions processing capability without feature flag


## 0.29.10 (2025-11-20)


### Bug Fixes

- JQ expression classifier would classify mixed single item and all payload context expressions to run on all of the payload


## 0.29.9 (2025-11-20)


### Improvements

- Only log HTTP response sizes for non-port.io domains.


## 0.29.8 (2025-11-18)


### Improvements

- CI: Release spec file by integration type rather dir name


## 0.29.7 (2025-11-17)


### Improvements

- Revise internal actions api header name


## 0.29.6 (2025-11-16)


### Improvements

- Enable `yield_items_to_parse` flag as default.


## 0.29.5 (2025-11-10)


### Bug Fixes

- Update unprocessed kinds metrics to have 'aborted' status when a resync is aborted


## 0.29.4 (2025-11-10)


### Bug Fixes

- Fix graceful shutdown handling (SIGTERM handling)


## 0.29.3 (2025-11-09)


### Improvements

- Updated starlette dependency


## 0.29.2 (2025-11-09)


### Bug Fixes

- Avoid waiting for empty task queues to release queue lock


## 0.29.1 (2025-11-06)


### Improvements

- Resolved Dependabot alerts


## 0.29.0 (2025-11-04)


### Improvements

- Add capability of running an execution agent


## 0.28.18 (2025-10-27)


### Bug Fixes

- Remove assume length by reading the response for logging
- Fixed publish core image Github action


## 0.28.18 (2025-10-27)


### Bug Fixes

- Fix logging exception on process finish
- Fixed serialization issue caused by Decimal objects returned from ijson.items_coro during jq transformation when yield_items_to_parse is enabled


## 0.28.17 (2025-10-26)


### Bug Fixes

- Prevent StreamConsumed error when there is no content-length header on response


## 0.28.16 (2025-10-21)


### Bug Fixes

- Add pagination to search entities API call


## 0.28.15 (2025-10-20)


### Bug Fixes

- Fix examples construction on items_to_parse (extra nesting removed)
- Fix onload process from fs in items_to_parse with no yield_items_to_parse branch


## 0.28.14 (2025-10-15)


### Bug Fixes

- Fix items_to_parse without yield_items_to_parse bug on array data type
- Fix items_to_parse group_complex_mapping_value bug


## 0.28.13 (2025-10-03)


### Improvements

- Improved cache key generation for instance/class methods in Ocean's caching utilities
- Added comprehensive test coverage for cache decorators on instance/class/static methods


## 0.28.12 (2025-09-30)


### Bug Fixes

- Change raw data timestamp from to int with miliseconds


## 0.28.11 (2025-09-28)


### Bug Fixes

- Change raw data timestamp from sting to int


## 0.28.10 (2025-09-26)


### Bug Fixes

- Convert Entity dictionary identifiers to consistent json representation
- Fix buggy check in EntityMapping that always resolves to False


## 0.28.9 (2025-09-21)


### Bug Fixes

- revert memory optimization commit


## 0.28.8 (2025-09-21)


### Improvements

- added extractionTimestamp to post_integration_raw_data


## 0.28.7 (2025-09-16)


### Improvements

- Support for events which their payload offloaded to the fs
- Memory optimizations of itemstoparse feature


## 0.28.6 (2025-09-16)


### Improvements

- Add secrets to github ocean secrets


## 0.28.5 (2025-09-16)


### Bug Fixes

- Fix user ocean permissions on `/etc/ssl/certs`


## 0.28.4 (2025-09-10)


### Bug Fixes

- Using `spawn` startup method in the mutliprocessing module for windows machines that doesn't support `fork`


## 0.28.3 (2025-08-28)


### Improvements

- Never send empty eventId


## 0.28.2 (2025-08-28)


### Improvements

- Added integration status report on sigterm


## 0.28.1 (2025-08-27)


### Improvements

- Fixed wrong filtered out metric calculation


## 0.28.0 (2025-08-19)


### Improvements

- Made HTTP retry config extensible with new RetryConfig class and callback to apply per-integration policies without code changes.
- Added rate-limit aware retries through configurable retry-after headers (e.g., X-RateLimit-Reset) and additional retry status codes that extend safe defaults.
- Control max_attempts/base_delay/jitter_ratio/max_backoff_wait and override retryable_methods via callback.


## 0.27.10 (2025-08-24)


### Improvements

- Added ingest url support


## 0.27.9 (2025-08-20)


### Improvements

- Fixed reconciliation metrics not updating properly during sync
- Removed premature cleanup of Prometheus metrics after subprocess finish to fix reconciliation stuck on pending
- Enhanced sync state tracking across different phases


## 0.27.8 (2025-08-18)


### Improvements

- added more logs to sync metrics in order to investigate reconciliation pending bug


## 0.27.7 (2025-08-15)


### Improvements

- fixed log level in ingest logs


## 0.27.6 (2025-08-13)


### Improvements

- Add streaming requests.


## 0.27.5 (2024-08-13)


### Improvements

- Bump fastapi to version 0.116.0 - fix Starlette has possible denial-of-service vector when parsing large files in multipart forms (< 0.47.2)


## 0.27.4 (2025-08-12)


### Bug Fixes

- Fix kafka broker list for Terraform


## 0.27.3 (2025-08-11)


### Bug Fixes

- Items to parse can be set when there is an item object on the root level by set the itemsToParseName param


## 0.27.2 (2025-08-07)


### Bug Fixes

- Move the items to parse logic to be yielded from the generator to support ocean's logic.


## 0.27.1 (2025-08-10)


### Bug Fixes

- Ensure deletion metrics always being sent on reconceliation


## 0.27.0 (2025-08-03)


### Improvements

- Enhanced webhook event processing with GroupQueue implementation

Introduced GroupQueue to ensure exclusive processing per group while allowing parallel processing across different groups
Multiple workers can now process webhook events from different groups concurrently, improving throughput
FIFO ordering is maintained within each group to preserve event sequence integrity
Added automatic lock timeout mechanism to recover from frozen or hung workers
Implemented context-based group tracking using ContextVar for cleaner worker-to-group association

- Performance optimizations
Configurable number of workers per webhook path (event_workers_count)
Reduced contention by allowing concurrent processing of independent groups
Improved resource cleanup and state management after processing


## 0.26.3 (2025-08-04)


### Bug Fixes

- Added permissions for the ocean user to access and write to the /app/.config directory for OAuth configuration.


## 0.26.2 (2025-08-03)


### Improvements

- Add posting integration raw data to lakehouse


## 0.26.1 (2025-07-20)


### Improvements

- Added limited sudo permissions for Ocean user to execute update-ca-certificates command


## 0.26.0 (2025-07-16)


### Improvements

- Use new and efficient datasource route


## 0.25.5 (2025-07-16)


### Improvements

- Fix Dependabot vulnerability by poetry install


## 0.25.4 (2025-07-16)


### Improvements

- Add logging for integrations's response body size.


## 0.25.3 (2025-07-15)


### Bug Fixes

- Fixed dockerfile's ocean user argument position to be under the last FROM


## 0.25.2 (2025-07-13)


### Improvements

- Introduced Ocean user's id (999) as the default id for security purposes
- Added rwX permissions to the Ocean user to write and read certificates
- Fixed raise of issue with an entity which has a relation that the blueprint doesn't


## 0.25.1 (2025-07-07)


### Improvements

- Add failed mapping if all values filtered out


## 0.25.0 (2025-07-02)


### Improvements

- Added extraction of the deletion process from the main process if multi processing is enabled


## 0.24.22 (2025-07-02)


### Bug Fixes

- Fix trailing slash issue


## 0.24.21 (2025-06-30)


### Bug Fixes

- Fixed url in PUT metrics route


## 0.24.20 (2025-06-26)


### Improvements

- Added resource kind to context of process initiation


## 0.24.19 (2025-06-25)


### Bug Fixes

- Fixed issue with resync function not retuning the success value


## 0.24.18 (2025-06-23)


### Bug Fixes

- Fixed issue with upserts when there are entities with different blueprints in the same batch from live events


## 0.24.17 (2025-06-23)


### Bug Fixes

- Update cache folder to be in /tmp.
- Use root user in smoke test.


## 0.24.16 (2025-06-22)


### Improvements

- Add ocean user to docker file.


## 0.24.15 (2025-06-22)


### Bug Fixes

- Fixed metrics tracking for raw data processing.


## 0.24.14 (2025-06-22)


### Improvements

- Reduce bulk upserts concurrency.


## 0.24.13 (2025-06-22)


### Improvements

- Reduce bulk upserts concurrency.


## 0.24.12 (2025-06-19)


### Improvements

- Update packages.


## 0.24.11 (2025-06-16)


### Bug Fixes

- Prevented unhandled exception when webhook event is received for resource types not present in mapping but can be handled by processors.


## 0.24.10 (2025-06-15)


### Bug Fixes

- Fixed overwriting syncing state metrics reporting during resource processing


## 0.24.9 (2025-06-15)


### Improvements

- Added support for mapping icons as part of ocean integration mappings.


## 0.24.8 (2025-06-11)


### Bug Fixes

- Fixed missing syncing state metrics reporting during resource processing


## 0.24.7 (2025-06-11)


### Bug Fixes

- Update is oauth enabled condition to check if a path to oauth token is set.
- Update requests.


## 0.24.6 (2025-06-09)


### Improvements

- Added a check to not start upserting / deleting if we have 0 entities to update / delete.


## 0.24.5 (2025-06-09)


### Improvements

- Made on_start tasks start regardless of the Uvicorn server startup.


## 0.24.4 (2025-06-08)


### Improvements

- Refined error phase metrics for resource registration and resync.


## 0.24.3 (2025-06-08)


### Improvements

- Using Port bulk upserts api in resyncs in all Ocean.


## 0.24.2 (2025-06-04)


### Improvements

- Set process_execution_mode default to multi_process.


## 0.24.1 (2025-06-03)


### Improvements

- Using Port bulk upserts api in resyncs in Ocean SaaS


## 0.24.0 (2025-06-03)


### Improvements

- Experimental - using Port bulk upserts api in resyncs


## 0.23.5 (2025-06-01)


### Bug Fixes

- Update poetry lock.
- Fix PROMETHEUS_MULTIPROC_DIR in docker file.
- Skip deleteing entities if subprocess fails.
- Clean up PROMETHEUS_MULTIPROC_DIR only in multiprocess mode.


## 0.23.4 (2025-05-29)


### Improvements

- Fixed metrics urls and added reconciliation kind to report


## 0.23.3 (2025-05-28)


### Bug Fixes

- Asyncio lock error in subprocess's http request.
- PROMETHEUS_MULTIPROC_DIR default missing.


## 0.23.2 (2025-05-28)


### Improvements

- Replaced based image to use echo images in order to reduce vulnerability exposure


## 0.23.1 (2025-05-27)


### Bug Fixes

- Event loop is blocked by waiting for a process.


## 0.23.0 (2025-05-27)


### Features

- Add Multiprocessing mode to ocean accessible via the OCEAN__PROCESS_EXECUTION_MODE env variable with possible values - multi_process/single_process.
- Add caching to ocean that is saved on disk or memory accessible via OCEAN__CACHING_STORAGE_MODE env variable with possible values - disk/memory.
- Add support for multiprocessing to prometheus accessible via the PROMETHEUS_MULTIPROC_DIR env variable.


## 0.22.12 (2025-05-26)


### Improvements

- Enhanced logs on integration initialization


## 0.22.11 (2025-05-25)


### Improvements

- Enhanced metrics reporting by implementing direct integration with Port's metrics endpoint for improved monitoring and observability


## 0.22.10 (2025-05-20)


### Improvements

- Fix Dependabot vulnerabilities


## 0.22.9 (2025-05-18)


### Improvements

- Enhanced Ocean metrics event structure for better data organization and analysis
- Expanded metrics collection points to provide more comprehensive monitoring capabilities


## 0.22.8 (2025-05-15)


### Improvements

- Enhanced error logging by including trace IDs for server errors


## 0.22.7 (2025-05-12)


### Bug Fixes

- Fixed case where new installation of an integration resulted with errors on installing a package


## 0.22.6 (2025-05-06)


### Improvements

- Display a validation error if the mapping is not configured correctly.


## 0.22.5 (2025-04-27)


### Bug Fixes

-Resolved "h11 accepts some malformed Chunked-Encoding bodies" h11 vulnerability


## 0.22.4 (2025-04-15)


### Features

-Refactored logger setup to generate unique instance IDs.
-Renamed try_get_hostname to resolve_hostname for clarity.
-Removed redundant instance parameter from setup_logger.


## 0.22.3 (2025-04-15)


### Features

- Added inctance and hostname to logger configuration.
- Updated setup_logger function to include inctance.
- Generated unique inctance in run function.
- Enhanced log format to include inctance.


## 0.22.2 (2025-04-06)


### Bug Fixes

- Fixed entityDeletionThreshold not sent as part of the initial port app configuration.


## 0.22.1 (2025-04-02)


### Features

- Added support for team search query in entity mapping
- Enhanced batch_upsert_entities to return tuples with success status.
- Improved null property handling in entity field comparisons.
- Updated upsert logic to use batch upsert consistently.
- Added unit tests for null property handling in entity comparisons.


## 0.22.0 (2025-03-17)


### Features

- Added metrics reporting capability using promethues, which can be accessible through the /metrics route.


## 0.21.5 (2025-03-12)


### Improvements

- Updated LiveEventsProcessorManager to fetch the latest port app configuration for each event by calling `get_port_app_config(use_cache=False)`.
- This change ensures that the processor manager always uses the most current configuration when handling events.


## 0.21.4 (2025-03-12)


### Improvements

- Updated core dependencies (jinja 3.1.6, confluent-kafka 2.8.2 and cryptography =43.0.1,<45.0.0)


## 0.21.3 (2025-03-09)


### Improvements

- Add minimum entities to map before searching


## 0.21.2 (2025-03-09)


### Improvements

- Add configurable event processing timeouts to Ocean


## 0.21.1 (2025-03-09)


### Bug Fixes

- fixed wrong integration version showing in UI and API by moving the check of OCEAN__INITIALIZE_PORT_RESOURCES=false to after the patch


## 0.21.0 (2025-03-01)


### Features

- Added `on_resync_start` and `on_resync_complete` hooks to the `SyncRawMixin` class to allow integrations to run code before and after a resync.

### Bug Fixes

- Fixed `ocean new` on Unix-like systems failing with `FileNotFoundError` (#1402)
- Fixed cancelled error handling while running resync


## 0.20.4 (2025-02-25)


### Bug Fixes

- Converted should_process_event and get_matching_kinds methods to async.
- Enhanced error handling to process successful results even if some processors fail.
- Updated tests to validate async methods and error handling improvements.
- Added a new integration test for webhook processing with mixed processor outcomes.


## 0.20.3 (2025-02-24)


### Improvements

- Changing log level for frequent error


## 0.20.2 (2025-02-23)


### Bug Fixes

- Validate feature flag for get config in new integrations - outside of mixin


## 0.20.1 (2025-02-23)


### Bug Fixes

- Validate feature flag for get config in new integrations


## 0.20.0 (2025-02-20)


### Features

- Added comprehensive live events support in Ocean Core:
  - Introduced `LiveEventsMixin` for standardized live event handling across integrations
  - Added methods for resource mapping, entity deletion threshold, and data processing
  - Enhanced `AbstractWebhookProcessor` with live events integration
  - Added robust retry logic and lifecycle management for webhook processing
  - Implemented history-preserving entity deletion and recreation for live events


## 0.19.3 (2025-02-19)


### Features

- Added new `base_url` to Ocean Core. This will be used to deprecate the `OCEAN__INTEGRATION__CONFIG__APP_HOST` usage.


## 0.19.2 (2025-02-19)


### Bug Fixes

- Fixed non awaited coroutine for provisioned integrations


## 0.19.1 (2025-02-18)


### Features

- Verify Provision enabled integrations

### Bug Fixes

- Ensure no race condition with externally created integrations


## 0.19.0 (2025-02-16)


### Features

- Added capability to read configurations from a file.
- Add option to periodically keep the integration's configuration updated with the file's configuration.
- Add reloading configuration on retry


## 0.18.9 (2025-02-07)


### Improvements

- Added option to destroy integration config while performing defaults clean cli command: `ocean defaults clean --force --wait --destroy`


## 0.18.8 (2025-02-04)


### Bug Fixes

- Fix flaky tests


## 0.18.7 (2025-01-29)


### Improvements

- Reduce cases of mass deletion of entities on resync by adding threshold for deletion


## 0.18.6 (2025-01-29)


### Improvements

- Entity diff calculation only on resync


## 0.18.5 (2025-01-28)


### Bug Fixes

- Fixed an issue where the integration would delete all entities if the Port app configuration was empty


## 0.18.4 (2025-01-22)


### Improvements

- added check diff entitites to reduce load from port to all integrations


## 0.18.3 (2025-01-22)


### Improvements

- Opt-in integration resource provision by Port


## 0.18.2 (2025-01-21)


### Improvements

- Updated the search entities query sent to port with one rule of identifier instead of many


## 0.18.1 (2025-01-21)


### Improvements

- Updated the search entities query sent to port with blueprint


## 0.18.0 (2025-01-15)


### Improvements

- Introduced a new entity diff resolver to reduce port system load by comparing entities and upserting changed entities only


## 0.17.8 (2025-01-15)


### Bug Fixes

- Fixed vulnerability in the jinja package that is resolved by updating to 3.1.5


## 0.17.7 (2025-01-08)


### Bug Fixes

- Fixed a bug where creating an integration with WEBHOOKS_ONLY event listener failed.

### Improvements

- Added jira integration running config to vscode.


## 0.17.6 (2025-01-08)


### Bug Fixes

- Fixed a bug where the `unregister_raw` and `register_raw` were not handling right the errors and misconfigured entity keys


## 0.17.5 (2025-01-07)


### Bug Fixes

- Explicit poetry version due to major version (2.0.0) breaking the CI


## 0.17.4 (2024-12-31)


### Bug Fixes

- Adjusted log terminology
- Failed transformations counter now increments for all cases (None (null / missing), empty)


## 0.17.3 (2024-12-31)


### Bug Fixes

- Added support for empty values for JQ mapping logs
- Added tests to assert for proper response when JQ is missmapped or values are empty


## 0.17.2 (2024-12-31)


### Bug Fixes

- Fixed lint failures


## 0.17.1 (2024-12-31)


### Bug Fixes

- Fixed lint failure for resources that have two `on_resync` decorators


## 0.17.0 (2024-12-31)


### Features

- Added new webhooks only event listener mode. This event listener handles only webhook invocations and raises error once used for resync.


## 0.16.1 (2024-12-25)


### Bug Fixes

- Added new info log for JQ mapping per batch to notify of misconfigured JQ mappings between a property and the JQ target


## 0.16.0 (2024-12-24)


### Improvements

- When `createMissingRelatedEntities` is set to `false` and upserting entity failed on not existing entity, the entity will be gathered to the end of the resync and will try sorting all
  the failed entities through a topological sort and upsert them as well
- Test upsert with dependencies, with self circular dependency and external entity dependency.

### Bug Fixes

- When experiencing cyclic error on topological sort try unsorted upsert of the entities
- Fix topologicals sort tree creation so an entity cannot be its own dependency


## 0.15.3 (2024-12-22)


### Bug Fixes

- Extended `Ocean new` cli command to fill out more information for the user and also fixed wrong output


## 0.15.2 (2024-12-15)


### Improvements

- Add handling for different installation types compatibility


## 0.15.1 (2024-12-15)


### Bug Fixes

- Changed `SaasOauth` runtime to `SaasOauth2`


## 0.15.0 (2024-12-12)


### Features

- Added `SaasOauth` runtime support


## 0.14.7 (2024-12-09)


### Bug Fixes

- Remove specific timeout for search request in favor of global timeout.
- Update `handle_request` to use method for indentifying retryable requests.
- Set upsert entenies as retryable.
- Update the condition upon which the JWT token is refreshed so it will refresh on expiration instead of only after.


## 0.14.6 (2024-12-04)


### Improvements

- Added a warning log for cases where the Integrations are provided with a personal token and not with machine credentials.


## 0.14.5 (2024-12-03)


### Improvements

- Add performance test framework


## 0.14.4 (2024-12-03)


### Bug Fixes

- Add try/except block on httpx transport of ocean client to log timeouts and other exceptions (Client timeouts not recorded)


## 0.14.3 (2024-11-25)


### Improvements

- Support the reduction of Port rate limit in the integrations.


## 0.14.2 (2024-11-24)


### Bug Fixes

- Fix ocean new.


## 0.14.1 (2024-11-13)


### Improvements

- Added a decorator to help with caching results from coroutines.


## 0.14.0 (2024-11-12)


### Improvements

- Add support for choosing default resources that the integration will create dynamically


## 0.13.1 (2024-11-12)


### Bug Fixes

- Fix memory leak due to repetitive registration of FastAPI routes


## 0.13.0 (2024-11-10)


### Improvements

- Bump python from 3.11 to 3.12 (0.13.0)


## 0.12.9 (2024-11-07)


### Bug Fixes

- Await logger writing exception on exit (Integration logs not being ingested)
- Await logger thread on exit (Integration logs not being ingested)
- Serialize exception (Integration logs not being ingested)


## 0.12.8 (2024-11-04)


### Improvements

- Bump fastapi to version 0.115.3 - fix Starlette Denial of service (DoS) via multipart/form-data (0.12.8)


## 0.12.7 (2024-10-23)


### Bug Fixes

- Fixed get_integration_ocean_app test fixture configuration injection (0.12.7)


## 0.12.6 (2024-10-20)


### Bug Fixes

- Fixed get_integration_resource_config assumption for port-app-config files to be of .yaml extension only (0.12.6)


## 0.12.5 (2024-10-21)


### Bug Fixes

- Fixed get_integration_resource_config assumption for port-app-config files to be of .yml extension only (0.12.5)


## 0.12.3 (2024-10-09)


### Improvements

- Updated docker base image to improve security vulnerabilities


## 0.12.2 (2024-10-06)


### Improvements

- Added a util `semaphore_async_iterator` to enable seamless control over concurrent executions.


## 0.12.1 (2024-10-02)


### Bug Fixes

- Fixed a bug when running jq with iterator that caused the integration to crash
- Reverted image to `python:3.11-slim-buster` to fix the issue with the alpine image


## 0.12.0 (2024-10-01)


### Improvements

- Replace `python:3.11-slim-bookworm` with `python:3.11-alpine` to reduce dependencies and fix vulnerabilities

### Bug Fixes

- Fixed smoke tests to run concurrently and clean up after themselves


## 0.11.0 (2024-09-29)


### Improvements

- Replace pyjq with jq.py to bump jq version from 1.5.2 to 1.7.1


## 0.10.12 (2024-09-19)


### Bug Fixes

- Fixed updating state of resync when the resync is being cancelled by a new resync event


## 0.10.11 (2024-09-17)


### Improvements

- Add smoke test with a live integration to validate core changes


## 0.10.10 (2024-09-12)


### Bug Fixes

- Fixed failing on initialization of the integration when one of the actions exists in port

### Improvements

- Added fix lint command to the makefile as well as the pre-commit hook


## 0.10.9 (2024-09-05)


### Bug Fixes

- Replaced StopAsyncIteration with a return statement to ignore prevent errors in cases where empty tasks are sent to the stream_async_iterators_tasks function


## 0.10.8 (2024-09-04)


### Bug Fixes

- Avoid raising exception when receiving ReadTimeout on batch upsert entities
- Increased both internal port client and third party client timeout to handle long requests


## 0.10.7 (2024-08-28)


### Improvements

- Add search identifier support (Allow to run a search query to find the identifier of the entity as part of the mapping)


## 0.10.6 (2024-08-31)


### Bug Fixes

- Fixed error log when looking for existence of integration on initialization


## 0.10.5 (2024-08-27)


### Improvements

- Test support and helpers


## 0.10.4 (2024-08-28)


### Bug Fixes

- Fixed upsert entity failure when saving modified data for search relations calculations


## 0.10.3 (2024-08-28)


### Bug Fixes

- Bugfix Semaphores get fail when moving to the next scheduled resync when syncing a large number of entities, using a single event loop for all threads


## 0.10.2 (2024-08-26)


### Bug Fixes

- Reverted last bugfix


## 0.10.1 (2024-08-26)


### Bug Fixes

- Fixed unhashable type: 'dict' error when trying to delete entities with search identifier/relations


## 0.10.0 (2024-08-19)


### Improvements

- Add support for reporting the integration resync state to expose more information about the integration state in the portal
- Fix kafka listener never ending resync loop due to resyncState updates


## 0.9.14 (2024-08-19)


### Bug Fixes

- Fixed an issue causing the cli to fail in a directory with no pyproject.toml in it


## 0.9.13 (2024-08-13)


### Improvements

- Changed action CREATE route to use new v2 option


## 0.9.12 (2024-08-06)


### Bug Fixes

- Fixed resync issue when calculating the diff of entities failed due to search identifier in relation mapping


## 0.9.11 (2024-08-05)


### Bug Fixes

- Not showing misleading error message if port state is empty


## 0.9.10 (2024-08-04)


### Bug Fixes

- Fixed & Aligned scaffolding files


## 0.9.9 (2024-08-04)


### Bug Fixes

- Fixed an issue where passing an object for OCEAN__INTEGRATION__CONFIG that holds an object might not be parsed correctly and cause validation error for invalid type (#1)


## 0.9.8 (2024-08-01)


### Bug Fixes

- Fixed an issue where a `ValueError` was raised in `unregister_raw` method due to incorrect unpacking of results from asyncio.gather. The fix involved using zip to properly handle the output and ensure both entities and errors are processed correctly.


## 0.9.7 (2024-07-31)


### Bug Fixes

- Fix vulnerabilities and bump versions of dependencies
- Add python-dateutil to the core dependencies
- Fix misspelling in the `bump-all.sh` script


## 0.9.6 (2024-07-30)


### Bug Fixes

- Flush all remaining buffered logs when exiting application


## 0.9.5 (2024-07-23)


### Bug Fixes

- Initialize missing _port_app_config


## 0.9.4 (2024-07-09)


### Bug Fixes

- Handle non existing config mapping for cases where the integration was created by SAAS and the config mapping was not set


## 0.9.3 (2024-07-08)


### Improvements

- Added Ocean integration config to remove all environment variables from jq access
- Added log for when receiving invalid port app config mapping


## 0.9.2 (2024-07-05)


### Improvements

- Added log of the used integration mapping for each resync event
- Added log when failed on processing jq mapping for raw result

### Bug Fixes

- Fixed an issue where raw results were not being sent if raw data didn't map to any entity


## 0.9.1 (2024-06-23)


### Bug Fixes

- Safely get changelogDestination key instead of accessing it directly


## 0.9.0 (2024-06-19)


### Features

- Added validation of whether the integration can run in the desired runtime


## 0.8.0 (2024-06-16)


### Improvements

- Add search relation support (Allow to to run a search query to find the relation to the entity as part of the mapping)


## 0.7.1 (2024-06-13)


### Bug Fixes

- Fixed values unpack error in register_raw


## 0.7.0 (2024-06-13)


### Improvements

- Added pydantic's dotenv extra to the core dependencies for reading .env files on the integration startup
- Added .python-version to the repository for easier setup with pyenv install


## 0.6.0 (2024-06-10)


### Improvements

- Changed initialization to always apply default mapping if no other mapping is configured


## 0.5.27 (2024-06-05)


### Bug Fixes

- Fixed incorrect pydantic validation over the integration settings


## 0.5.26 (2024-06-04)


### Bug Fixes

- Fixed an issue causing integrations with no configuration to fail during the initialization process


## 0.5.25 (2024-06-03)


### Bug Fixes

- Fixed faulty error handling caused by gather_and_split_errors_from_results raising errors that are not directly under BaseException (#1)


## 0.5.24 (2024-06-02)


### Improvements

- Improved exception propagation for the entity processing (#1)
- QOL utility (`core.utils.gather_and_split_errors_from_results`) for when calling `asyncio.gather` with the `return_exceptions` parameter set to `True` and there is need for separating the errors from the data itself (#2)

### Bug Fixes

- Fixed unhandled exceptions caused by the entity parsing, resulting in the integration freezing (#1)


## 0.5.23 (2024-05-30)


### Improvements

- Updated the base image used in the Dockerfile that is created during integration scaffolding from `python:3.11-slim-buster` to `python:3.11-slim-bookworm`


## 0.5.22 (2024-05-29)


### Bug Fixes

- Fixed an issue in `send_raw_data_examples` when there are slashes in integration kind


## 0.5.21 (2024-05-26)


### Features

- Added `send_raw_data_examples` integration config to allow sending raw data examples from the third party API to port (on resync), for testing and managing the integration mapping


## 0.5.20 (2024-05-26)


### Improvements

- Made config.yaml file optional in the integration setup process.
- Integration type is now determined by the name specified in the pyproject.toml file.
- Switched to using the FastAPI lifespan feature instead of the deprecated on_shutdown and on_start methods.

### Bug Fixes

- Fixed the FastAPI server staying stale after shutdown by using the FastAPI lifespan feature for handling shutdown signals, preventing override of the shutdown process.
- Fixed issue with integration continuing to run after shutdown by canceling the resync async generator task.


## 0.5.19 (2024-05-16)


### Improvements

- Added caching to port-app-config.yml retrieval from port api (only for live events)


## 0.5.18 (2024-05-12)


### Improvements

- Added a util function that allows to run multiple asynchronous tasks in a bounded way to prevent overload and memory issues
- Use that utility when calculating JQ mapping for raw entities


## 0.5.17 (2024-05-01)


### Bug Fixes

- Fixed an issue in creating a child event context from the parent context by removing an unnecessary line of code


## 0.5.16 (2024-05-01)


### Features

- Allowing override of parent event context in ocean's event context manager


## 0.5.15 (2024-04-30)


### Bug Fixes

- Fixed error in `register_raw` when there's no relevant mappings for a specific kind


## 0.5.14 (2024-04-24)


### Improvements

- Implemented real-time entity deletion exclusively for instances that haven't matched any selectors.
- Change the JQ calculation to process only identifier and blueprint for raw entities not selected during real-time events to only get the required data for the delete.


## 0.5.13 (2024-04-17)


### Features

- Delete entities that doesn't passed the selector on real time events


## 0.5.12 (2024-04-12)


### Features

- Added a util function that allows to iterate over a list of async iterators and stream the results of each iterator as they are available


## 0.5.11 (2024-04-11)


### Improvements

- Improved the handling of integration entities by adding retries and running it after the upsert to prevent blocking the resync
- Changed entities search timeout to 30 seconds to prevent blocking the resync

### Features

- Added a way to enable request retries for any request even if its request method is not part of the retryable methods


## 0.5.10 (2024-04-10)


### Bug Fixes

- Fixed application settings to be loaded from the environment variables

### Improvements

- Added integration version label to docker


## 0.5.9 (2024-03-30)


### Bug Fixes

- Fixed a bug where every time after the first token expiration, the framework didn't actually marked that the token got refreshed, causing the token to be refreshed every time when a request is made to Port. (#1)


## 0.5.8 (2024-03-27)


### Bug Fixes

- Fixed a bug in loguru which fails to deserialize an exceptions (#1)


## 0.5.7 (2024-03-20)


### Features

- Added the ability to map entities from raw array attributes by introducing `itemsToParse` key in the mapping configuration


## 0.5.6 (2024-03-17)


### Features

- Added array to possible integration configuration types (PORT-7262)


## 0.5.5 (2024-03-06)


### Bug Fixes

- Changed caching to detect changes in params of function (#1)


## 0.5.4 (2024-03-03)


### Bug Fixes

- Fixed an issue where a failure in the entity processing step might fail the whole resync (#1)


## 0.5.3 (2024-03-03)


### Improvements

- Cahnged the JQ Entity processor to work with async callss to allow better parallelism and async work (#1)


## 0.5.2 (2024-02-21)


### Bug Fixes

- Fixed an issue causing the integration to crash when passing a sensitive configuration with invalid regex characters due to a missing escaping (PORT-6836)


## 0.5.1 (2024-02-20)


### Features

- Added handling for kafka consumer empty partition assignment and shutting the application down with an error (PORT-5475)
- Added QOL decorator to help with caching the third party response (PORT-5475_2)

### Improvements

- Changed the Kafka consumer to run in the event loop in async instead of sync in another thread (PORT-5475)

### Bug Fixes

- Fixed an issue causing all the character to be redacted when passing empty string to a sensitive field


## 0.5.0 (2024-02-18)


### Features

- Added a method for ocean integration to redact sensitive information from the logs and automatically apply it to sensitive configurations and known sensitive patterns. (#1)
- Added an HTTP handler for Ocean logs to facilitate sending the logs to the Port. (#2)

### Improvements

- Seperated the `port_ocean.utils` file into multiple files within the `utils` folder to improve code organization. (#1)
- Changed the Ocean context to be a global variable instead of using Localstack, preventing the framework from re-initiating the context for each thread. (#2)

### Bug Fixes

- Fixed an issue where the event listener was causing the application to continue running even after receiving a termination signal. (#1)
- Fixed a bug that caused some termination signal handlers to not work by consolidating the signal listeners in a single class, as signals can only have one listener. (#2)


## 0.4.17 (2024-01-23)


### Features

- Added sonarcloud files for public integration scaffolding (PORT-6181)
- Replaced the `remove-docker` option from the `ocean new` cli with `private` & `public` flags (PORT-6181)


## 0.4.16 (2024-01-11)


### Improvements

- Increased the default timeout for requests to 3rd party targets to 30 seconds, and made it configurable (PORT-6074)


## 0.4.15 (2024-01-07)


### Bug Fixes

- Fixed issue causing app config with no team mapping to fail due the core using None when not set (PORT-5938)


## 0.4.14 (2024-01-07)


### Bug Fixes

- Fixed missing team parameter in the port app config model (PORT-5938)


## 0.4.13 (2023-12-31)


### Features

- Added capability to create pages as part of the integration setup (PORT-5689)

### Improvements

- Added integration and blueprints existence check before creating default resources (#1)
- Added verbosity to diff deletion process after resync (#2)


## 0.4.12 (2023-12-22)


### Bug Fixes

- Fixed `ocean new` scaffolding error `'collections.OrderedDict object' has no attribute 'public_integration'` (PORT-5728)


## 0.4.11 (2023-12-21)


### Improvements

- Added handling for aggregation properties when initializing the integration, so it will patch the aggregation properties after creating the relations (PORT-5717)
- Changed entity property in the `portResourceConfig` to be required instead of optional, as we don't support creation of blueprints as part of the app config (PORT-4549)


## 0.4.10 (2023-12-21)


### Improvements

- Wrapped the httpx async client with implementation that overrides the default transport class with custom transport to apply all default httpx features that are ignored when passing a custom transport instance. This allows the missing behevior of the http [proxy environment variable](https://www.python-httpx.org/environment_variables/#proxies) (PORT-5676)
- Changed deprecated `poetry lock --check` in the make files to `poetry check` (PORT-5711)

### Bug Fixes

- Changed the way we upsert and delete bulk of entities from the catalog to be batched rather than spawning all requests at once


## 0.4.9 (2023-12-19)


### Improvements

- Added a way to create the integration without the Dockerfile and .dockerignore to use the global Docker files when scaffolding a new integration.


## 0.4.8 (2023-12-13)


### Bug Fixes

- Fixed the incorrect search of entities by datasource, which was causing entities from older versions not to be deleted. (PORT-5583)


## 0.4.7 (2023-12-05)


### Improvements

- Allowing POST requests for getting port tokens to be retryable (PORT-5442)

### Bug Fixes

- Changed the default limitations and timeouts for requests to Port in order to handle PoolTimeout error caused by a large amout of requests sent in parallel (PORT-5442)


## 0.4.6 (2023-12-04)


### Bug Fixes

- Fixed a bug that triggered the integration to update during the initialization process when the integration already existed and the organization lacked default blueprints (PORT-5378).
- Fixed an issue where setting integration type or identifier that contains a capital letter will not show the integration in the UI (PORT-5399)


## 0.4.5 (2023-11-30)


### Features

- Added handling for transport errors like connection timeout error for outbound requests from ocean integrations and core (PORT-5369)
- Changed port request option `merge` to be true by default (PORT-5396)

### Improvements

- Changed the port request options defaults to be constructed in the port app config model instead of setting the defaults in many places (PORT-5369)


## 0.4.4 (2023-11-29)


### Features

- Added a httpx client that recreate itself on new threads using localproxy & localstack bundled with the `RetryTransport` transport featured in 0.4.3 (PORT-5333)

### Improvements

- Added `TokenRetryTransport` to the port client httpx client to handle connection errors and create new access tokens when the token is expiring while requesting (PORT-5333)
- Removed the retry handler decorator from the port client. Now using the `TokenRetryTransport` (PORT-5333)
- Handled `CycleError` for cyclic dependency in entities with better error message and ocean exception class (PORT-5333)


## 0.4.3 (2023-11-09)


### Features

- Added `RetryTransport` as a helper for retrying requests that integrations can use (PORT-5161)

### Bug Fixes

- Fixed kafka consumer to poll messages asynchronously, to avoid max poll timeout when running long resyncs (PORT-5160)
- Fixed a bug where the expiration of a Port token is not properly handled (PORT-5161)
- Fixed a bug where the `retry_every` didn't count failed runs as repetitions (PORT-5161)


## 0.4.2 (2023-11-04)


### Features

- Added the current integration version to the port requests for future features and better debugging (PORT-4310)

### Bug Fixes

- Added the `install/prod` command to the integration scaffold template as was intended (PORT-5107)
- Changed the serializing of the port app config so when initializing it there wont be any None or default values displayed in the UI (PORT-5108)

### Improvements

- Removed version field from the spec.yml in the scaffolded integration (Version will be taken from the pyproject.toml) (PORT-5107)
- Changed the integration type in spec.yml to be the integration slug when scaffolding a new integration (PORT-5107)
- Added more logs to the ocean package for better debugging of the integration (PORT-4780)
- Seperated `SyncRawMixin` from `SyncRawMixin` (moved `SyncRawMixin` to `core/integrations/mixins/sync_raw.py`)
- Improved code readability for `SyncRawMixin`


## 0.4.1 (2023-11-03)


### Bug Fixes

- Fixed the `initialize-port-resources` option in `ocean sail` to not be a flag.
- Changed default of `initialize-port-resources` to `true`.
- Catch all exceptions in the resync of ONCE event listener,to make sure the application will exit gracefully


## 0.4.0 (2023-10-31)


### Features

- Added support for running ocean integrations once and new ocean sail options to support it. As part of it we added ImmediateEventListener.


## 0.3.2 (2023-10-29)


### Improvements

- createMissingRelatedEntities + deleteDependentEntities are now defaulted to true


## 0.3.1 (2023-09-27)


### Bug Fixes

- Fix missing user agent when apply default resources on initialization (PORT-4813)


## 0.3.0 (2023-09-06)


### Deprecations

- Removed the `batch_work_size` configuration. Integrations should use the async generator syntax instead (PORT-4616)

### Features

- Added support for a configurable resync interval for integrations (PORT-4616)
- Added a new feature that will abort a running resync if a new resync is attempting to start (PORT-4619)

### Improvements

- Changed the way an empty port app config is handled in the `PortAppConfig Handler` (PORT-4483)
- Added yaml linter (#1)
- Removed the Ocean version parameter from the integration scaffold template, the version is now queried directly from the Ocean framework library used by the integration (#2)
- Changed the publish integration workflow to get the integration version from the `pyproject.toml` file of the integration and not from the `spec.yml` file (#3)

### Bug Fixes

- Fixed a bug that rollbacked all blueprints instead of only those created during integration setup, when the setup encountered an issue with blueprint creation
- Fixed a bug that caused values that resulted with a falsy jq evaluation to convert them to null. The values will now be ingested using their proper falsy representation (0 as 0, empty array as empty array, false as false, etc.)
- Fixed the injections of parameters to the `config.yaml` file, the injected values will now be wrapped with `""` (#1)


## 0.2.3 (2023-08-17)


### Features

- Added the ability to create and clean the defaults of an integration using the following CLI commands: `ocean defaults dock` and `ocean defaults clean` (dock-clean-defaults)


### Improvements

- Optimized dockerfile to produce smaller images (PORT-4485)
- Changed default log level to INFO in the cli

### Bug Fixes

- Fixed an issue with loading the configuration from the environment variables if the config is a dictionary
- Move Resource Config Selector class to public
- Handled delete events from change log where there is no after


## 0.2.2 (2023-08-11)


### Bug Fixes

- Fixed an issue causing the config yaml providers to not be parsed


## 0.2.1 (2023-08-09)


### Bug Fixes

- Fixed an issue causing ocean to convert the integration config objects to camelized objects


## 0.2.0 (2023-08-09)


### Breaking Changes

- Updated the `on_resync` generator to use a list of items instead of a single item

### Improvements

- Changed default log level to `INFO`
- Changed the extra object messages log level from `INFO` to `DEBUG`
- Removed a wrongful error log at the integration installation that says the integration does not exists

### Bug Fixes

- Added support for many relations for the same entity (PORT-4379)
- Added the resource config to the event context (PORT-4398)
- Fixed lack of support for multiple relations (PORT-4411)
- Added traceback output to the integration resync method exception log (PORT-4422)
- Fixed an issue that caused the jq `None` values for relations to become a string with the value `"None"` instead of being interpreted as `null` in JSON


## 0.1.3 (2023-08-02)


### Bug Fixes

- Fixed an issue preventing the setup of an integration with config values passed exclusively as environment variables. This fix also enables the option to deploy an integration to AWS ECS using Terraform (PORT-4379)


## 0.1.2 (2023-07-27)


### Breaking Changes

- All integration configuration variables are now passed to the integration code in snake_case format
- Renamed `port_ocean.config.integration` -> `port_ocean.config.settings`

### Features

- All the settings can now be set using environment variables with prefix of `OCEAN__{The name of the field}` and `__` between nested fields
- The broker field in the kafka settings now has the Port production brokers as the default value

### Improvements

- Using pyhumps to automatically camelize the aliases of the settings

### Bug Fixes

- Fixed a crash when there are no resources in the port-app-config


## 0.1.1 (2023-07-26)


### Breaking Changes

- Changed SAMPLE event listener to POLLING. (Make sure to update your `eventListener.type` field in your `config.yaml` for the integration) (PORT-4346)

### Improvements

- Seperated the cli commands to multiple files under the `port_ocean/cli/commands` folder (PORT-4303)
- Improved error messages from the PortClient (PORT-4337)

### Bug Fixes

- Fixed Webhook event listener not triggering
- Fixed PortClient using httpx async client from another event loop

  (PORT-4306)

- Fixed `ocean new` jinja crash for the config.yaml in the scaffold (PORT-4328)
- Fixed issue where the integration did not create the integration config on creation (PORT-4341)
- Fixed an issue with initializePortResources that caused failure for unknown file names on init (PORT-4343)


## 0.1.0 (2023-07-20)


### Features

- ### First version changelog

  #### Added

  - Handlers

    - Added entities state applier first port HTTP implementation.
    - Added entity processor first jq implementation.
    - Added port app config first port HTTP implementation.

  - Event Listeners

    - Added KAFKA event listener.
    - Added SAMPLE event listener.
    - Added WEBHOOK event listener.

  - Core

    - Added Ocean contexts & contexts global variables.
    - Added validation to the integration config according to its `.port/spec.yaml`.
    - Added a way to specify default resources to be created on installation.
    - Added a new way to return data from the resync using generators.
    - Added provider-based injection for the config yaml.

  - CLI
    - Added `ocean list` to list all public integrations in the port-ocean repo.
    - Added `ocean new` to scaffold an Ocean project.
    - Added `ocean pull` to pull one of the public integrations from the port-ocean repo.
    - Added `ocean sail` to run the integration.
    - Added `ocean version` to get the framework version.
    - Added `make new` to scaffold in the Ocean repository.

  (PORT-4307)
