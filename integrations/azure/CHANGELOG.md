# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.11.1 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.11.0 (2026-12-31)


### Features

- Added a trigger_copilot_agent action that sends a message to a Copilot Studio agent as the user who triggered the workflow (identity propagation)


## 0.10.20 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.10.19 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.10.18 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.10.17 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.10.16 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.10.15 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.10.14 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.10.13 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.10.12 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.10.11 (2026-12-24)


### Improvements

- Declared the Azure, Azure Foundry and Copilot Studio aliases in the integration spec


## 0.10.10 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.10.9 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.10.8 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.10.7 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.10.6 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.10.5 (2026-12-17)


### Improvements

- Security fix - bumped the transitive dependency oauthlib from 3.3.1 to 4.0.1 to fix CVE-2026-118669 and CVE-2026-49272


## 0.10.4 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.10.3 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.10.2 (2026-12-15)


### Improvements

- Copilot Studio agent components expose raw Dataverse definition YAML on the rawData catalog property


## 0.10.1 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.10.0 (2026-12-14)


### Improvements

- Enrich Copilot Studio agents with model series, web search, channels, template and publish status, and parse agent component definitions to expose tool, MCP server, skill, capability and knowledge source details.


## 0.9.0 (2026-12-13)


### Features

- Add Copilot Studio environment, agent, and agent component kinds to sync Power Platform environments and Copilot Studio agents with their components into Port.


## 0.8.9 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.8.8 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.8.7 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.8.6 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.8.5 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.8.4 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.8.3 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.8.2 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.8.1 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.8.0 (2026-11-30)


### Features

- >-
    foundry-conversation sync attaches __latestResponse (latest by created_at).
    Full resync builds it from cached response pagination; incremental uses one
    filtered GET per conversation. Invoke catalog sync sets it from the run's
    response body. Toggle with includeLatestResponse.


## 0.7.7 (2026-11-30)


### Improvements

- Self-service action inputs now extend Ocean core AbstractActionInput for consistent validation errors.


## 0.7.6 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.7.5 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.7.4 (2026-11-29)


### Improvements

- >
    Optional foundry-agent selector enrichToolbox (default false) copies toolbox extra
    fields (__skillNames, __mcpUrls, __a2aSubagents) onto agent rows; agent rows
    include __foundryPortalAgentUrl for the Foundry portal build UI.
    cancel_response requires agentId and accepts conversationId or responseId; when
    conversationId is set, every non-terminal response in that session is cancelled on
    the agent OpenAI protocol endpoint (responseId still cancels a single run when
    provided).


## 0.7.3 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.7.2 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.7.1 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.7.0 (2026-11-24)


### Features

- |
- Added `cancel_response` action to cancel in-flight Foundry Responses API invocations (factory timeout / cancel on stop).


## 0.6.4 (2026-11-24)


### Improvements

- Remove the AZURE_AI_FOUNDRY org feature flag gate on Foundry sync kinds so they appear in the Azure integration mapping UI without manual org opt-in.


## 0.6.3 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.6.2 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.6.1 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.6.0 (2026-11-23)


### Features

- Add Azure AI Foundry invoke_agent and invoke_model with Port toolbox (Port/GitHub MCP) wired on invoke. Prompt agents use useExistingToolbox (default false) — Port-owned port-mcps-<hash> create/reuse, or skip MCP with a warning when a foreign toolbox is present; opt in to merge into that toolbox. Hosted agents use toolboxName to upsert an existing toolbox (must exist) or omit to prepare port-mcps-<hash>. Also CustomKeys remint, optional gitAccessToken/gitProvider, opt-in createFoundryWebhooks, streaming, catalog enrichment, and reportInvocationStatus.


## 0.5.4 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.5.3 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.5.2 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.5.1 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.5.0 (2026-11-18)


### Features

- Add Azure AI Foundry management actions to the Azure integration (create/update/delete agent, deploy/delete model deployment) with optional immediate catalog sync after mutations. Create/update agent and deploy model accept a Claude-style `config` jqObject for pass-through API fields (tools, metadata, ARM sku/properties extras).


## 0.4.2 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.4.1 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.4.0 (2026-11-16)


### Features

- >-
    Add Foundry skill and toolbox sync kinds with optional ARM region filtering on
    project discovery, A2A sub-agent enrichment on toolboxes (normalize ARM
    connection ids), and SKILL.md content download for skills (throttled).


## 0.3.5 (2026-11-16)


### Improvements

- List Foundry conversation and response kinds via selectable endpointScopes (default agent protocol; optional project openai/v1 or both as separate stores), scoped to the integration Azure identity.


## 0.3.4 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.3.3 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.3.2 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.3.1 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.3.0 (2026-11-12)


### Features

- Gate Azure AI Foundry kinds behind a feature flag so they stay hidden in Port until an org is opted in.


## 0.2.4 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.2.3 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.2.2 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.2.1 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.2.0 (2026-11-11)


### Features

- Add Azure AI Foundry catalog sync to the Azure integration. Auto-discover Foundry projects across subscriptions via Microsoft.CognitiveServices/accounts/projects, and sync project data-plane kinds (foundry-agent, foundry-model-deployment, foundry-conversation, foundry-response, foundry-memory-store) with incremental sync, Foundry-aware 429 retries (retry-after-ms), configurable ARM project apiVersion, and conversation/response sinceDays capped at 30 to match Azure retention. Enable Port-hosted (SaaS) install with incremental sync; live events remain self-hosted via Event Grid / Terraform. Default tag mappings use `.tags // {}` so null Azure tags do not warn during transform.


## 0.1.475 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.1.474 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.1.473 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.1.472 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.1.471 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.1.470 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.1.469 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.1.468 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.1.467 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.1.466 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.1.465 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.1.464 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.1.463 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.1.462 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.1.461 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.1.460 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.1.459 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.1.458 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.1.457 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.1.456 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.1.455 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.1.454 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.1.453 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 0.1.452 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 0.1.451 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 0.1.450 (2026-10-06)


### Bug Fixes

- Bumped aiohttp to ^3.14.3 to fix CVE-2026-69244 (GHSA-cq5v-8q36-5273)


## 0.1.449 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 0.1.448 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 0.1.447 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 0.1.446 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 0.1.445 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 0.1.444 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 0.1.443 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 0.1.442 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 0.1.441 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 0.1.440 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 0.1.439 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 0.1.438 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 0.1.437 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 0.1.436 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 0.1.435 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 0.1.434 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 0.1.433 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 0.1.432 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 0.1.431 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 0.1.430 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 0.1.429 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 0.1.428 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 0.1.427 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 0.1.426 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 0.1.425 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 0.1.424 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 0.1.423 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 0.1.422 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 0.1.421 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 0.1.420 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 0.1.419 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 0.1.418 (2026-08-17)


### Bug Fixes

- Standardize towncrier generated changelog


## 0.1.417 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 0.1.416 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 0.1.415 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 0.1.414 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 0.1.413 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 0.1.412 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 0.1.411 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 0.1.410 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 0.1.409 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 0.1.408 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 0.1.407 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 0.1.406 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 0.1.405 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 0.1.404 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 0.1.403 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.1.402 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 0.1.401 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 0.1.400 (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 0.1.399 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 0.1.398 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 0.1.397 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 0.1.396 (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 0.1.395 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 0.1.394 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 0.1.393 (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 0.1.392 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 0.1.391 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 0.1.390 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 0.1.389 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 0.1.388 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 0.1.387 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 0.1.386 (2026-07-20)


### Improvements

- Upgraded integration dependencies (#1)


## 0.1.385 (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 0.1.384 (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


## 0.1.383 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.3


## 0.1.382 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.2


## 0.1.381 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.1


## 0.1.380 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.45.0


## 0.1.379 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.44.14


## 0.1.378 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.13


## 0.1.377 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.12


## 0.1.376 (2026-07-13)


### Improvements

- Bumped ocean version to ^0.44.11


## 0.1.375 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.10


## 0.1.374 (2026-07-12)


### Bug Fixes

- CloudEvents OPTIONS validation middleware now uses the ASGI scope path instead of `request.url.path` for route matching


## 0.1.373 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.9


## 0.1.372 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.8


## 0.1.371 (2026-07-09)


### Improvements

- Replaced legacy Azure event handlers with AbstractWebhookProcessor-based webhook processing


## 0.1.370 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.7


## 0.1.369 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.6


## 0.1.368 (2026-07-02)


### Improvements

- Bumped ocean version to ^0.44.5


## 0.1.367 (2026-06-30)


### Improvements

- Bumped ocean version to ^0.44.4


## 0.1.366 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.3


## 0.1.365 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.2


## 0.1.364 (2026-06-25)


### Improvements

- Bumped ocean version to ^0.44.1


## 0.1.363 (2026-06-25)


### Improvements

- All Pydantic imports modified to v1 in order to allow for gradual migration to v2


## 0.1.362 (2026-06-22)


### Improvements

- Bumped ocean version to ^0.43.19


## 0.1.361 (2026-06-15)


### Improvements

- Bumped ocean version to ^0.43.18


## 0.1.360 (2026-06-11)


### Improvements

- Bumped ocean version to ^0.43.17


## 0.1.359 (2026-06-09)


### Improvements

- Bumped ocean version to ^0.43.16


## 0.1.358 (2026-06-07)


### Improvements

- Bumped ocean version to ^0.43.15


## 0.1.357 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.14


## 0.1.356 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.13


## 0.1.355 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.12


## 0.1.354 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.11


## 0.1.353 (2026-06-01)


### Improvements

- Bumped ocean version to ^0.43.10


## 0.1.352 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.9


## 0.1.351 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.8


## 0.1.350 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.7


## 0.1.349 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.6


## 0.1.348 (2026-05-29)


### Improvements

- Bumped ocean version to ^0.43.4


## 0.1.347 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.3


## 0.1.346 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.2


## 0.1.345 (2026-05-26)


### Improvements

- Bumped ocean version to ^0.43.1


## 0.1.344 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.43.0


## 0.1.343 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.11


## 0.1.342 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.10


## 0.1.341 (2026-05-24)


### Improvements

- Bumped ocean version to ^0.42.9


## 0.1.340 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.8


## 0.1.339 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.7


## 0.1.338 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.6


## 0.1.337 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.5


## 0.1.336 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.4


## 0.1.335 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.3


## 0.1.334 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.2


## 0.1.333 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.1


## 0.1.332 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.0


## 0.1.331 (2026-05-13)


### Improvements

- Bumped ocean version to ^0.41.9


## 0.1.330 (2026-05-12)


### Improvements

- Bumped ocean version to ^0.41.8


## 0.1.329 (2026-05-07)


### Improvements

- Bumped ocean version to ^0.41.7


## 0.1.328 (2026-04-30)


### Improvements

- Bumped ocean version to ^0.41.6


## 0.1.327 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.1.326 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.1.325 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.4


## 0.1.324 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.3


## 0.1.323 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.2


## 0.1.322 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.1


## 0.1.321 (2026-04-20)


### Improvements

- Bumped ocean version to ^0.41.0


## 0.1.320 (2026-04-16)


### Improvements

- Bumped ocean version to ^0.40.7


## 0.1.319 (2026-04-15)


### Improvements

- Bumped ocean version to ^0.40.6


## 0.1.318 (2026-04-12)


### Improvements

- Added explicit Literal kind definitions, dedicated resource config models for Azure kinds and enabled custom kinds support in `AzurePortAppConfig` for schema validation


## 0.1.317 (2026-04-12)


### Improvements

- Bumped ocean version to ^0.40.5


## 0.1.316 (2026-04-09)


### Improvements

- Bumped ocean version to ^0.40.4


## 0.1.315 (2026-04-08)


### Improvements

- Bumped ocean version to ^0.40.3


## 0.1.314 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.2


## 0.1.313 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.1


## 0.1.312 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.0


## 0.1.311 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.39.1


## 0.1.310 (2026-04-05)


### Improvements

- Bumped ocean version to ^0.39.0


## 0.1.309 (2026-03-31)


### Bug Fixes

- Bumped `aiohttp` to `^3.13.4`, `azure-identity` to `^1.25.0`, and added `azure-core` `^1.39.0` to resolve security vulnerabilities in `aiohttp` and `azure-core`


## 0.1.308 (2026-03-30)


### Improvements

- Bumped ocean version to ^0.38.27


## 0.1.307 (2026-03-25)


### Improvements

- Bumped ocean version to ^0.38.24


## 0.1.306 (2026-03-24)


### Improvements

- Bumped ocean version to ^0.38.23


## 0.1.305 (2026-03-22)


### Improvements

- Bumped ocean version to ^0.38.22


## 0.1.304 (2026-03-19)


### Improvements

- Bumped ocean version to ^0.38.21


## 0.1.303 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.20


## 0.1.302 (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.19


## 0.1.301 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.18


## 0.1.300 (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.17


## 0.1.299 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.16


## 0.1.298 (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.14


## 0.1.297 (2026-03-12)


### Improvements

- Bumped ocean version to ^0.38.12


## 0.1.296 (2026-03-11)


### Improvements

- Bumped ocean version to ^0.38.11


## 0.1.295 (2026-03-10)


### Improvements

- Bumped ocean version to ^0.38.10


## 0.1.294 (2026-03-09)


### Improvements

- Bumped ocean version to ^0.38.9


## 0.1.293 (2026-03-08)


### Improvements

- Bumped ocean version to ^0.38.7


## 0.1.292 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.6


## 0.1.291 (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.5


## 0.1.290 (2026-03-02)


### Improvements

- Bumped ocean version to ^0.38.4


## 0.1.289 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.3


## 0.1.288 (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.2


## 0.1.287 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.1


## 0.1.286 (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.0


## 0.1.285 (2026-02-25)


### Improvements

- Bumped ocean version to ^0.37.3


## 0.1.284 (2026-02-24)


### Improvements

- Bumped ocean version to ^0.37.2


## 0.1.283 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.1


## 0.1.282 (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.0


## 0.1.281 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.36.0


## 0.1.280 (2026-02-17)


### Improvements

- Bumped ocean version to ^0.35.8


## 0.1.279 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.7


## 0.1.278 (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.6


## 0.1.277 (2026-02-12)


### Improvements

- Bumped ocean version to ^0.35.5


## 0.1.276 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.4


## 0.1.275 (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.3


## 0.1.274 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.1


## 0.1.273 (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.0


## 0.1.272 (2026-01-29)


### Improvements

- Bumped ocean version to ^0.34.0


## 0.1.271 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.1


## 0.1.270 (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.0


## 0.1.269 (2026-01-26)


### Improvements

- Bumped ocean version to ^0.32.17


## 0.1.268 (2026-01-22)


### Improvements

- Bumped ocean version to ^0.32.16


## 0.1.267 (2026-01-21)


### Improvements

- Bumped ocean version to ^0.32.15


## 0.1.266 (2026-01-20)


### Improvements

- Bumped ocean version to ^0.32.14


## 0.1.265 (2026-01-16)


### Improvements

- Bumped ocean version to ^0.32.13


## 0.1.264 (2026-01-15)


### Improvements

- Bumped ocean version to ^0.32.12


## 0.1.263 (2026-01-14)


### Improvements

- Bumped ocean version to ^0.32.11


## 0.1.262 (2026-01-11)


### Improvements

- Bumped ocean version to ^0.32.10


## 0.1.261 (2025-12-24)


### Improvements

- Bumped ocean version to ^0.32.9


## 0.1.260 (2025-12-23)


### Improvements

- Bumped ocean version to ^0.32.8


## 0.1.259 (2025-12-22)


### Improvements

- Bumped ocean version to ^0.32.7


## 0.1.258 (2025-12-18)


### Improvements

- Bumped ocean version to ^0.32.5


## 0.1.257 (2025-12-16)


### Improvements

- Bumped ocean version to ^0.32.4


## 0.1.256 (2025-12-15)


### Improvements

- Bumped ocean version to ^0.32.3


## 0.1.255 (2025-12-14)


### Improvements

- Bumped ocean version to ^0.32.2


## 0.1.254 (2025-12-10)


### Improvements

- Bumped ocean version to ^0.32.1


## 0.1.253 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.32.0


## 0.1.252 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.7


## 0.1.251 (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.6


## 0.1.250 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.4


## 0.1.249 (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.3


## 0.1.248 (2025-12-07)


### Improvements

- Bumped ocean version to ^0.31.2


## 0.1.247 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.1


## 0.1.246 (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.0


## 0.1.245 (2025-12-03)


### Improvements

- Bumped ocean version to ^0.30.7


## 0.1.244 (2025-12-01)


### Improvements

- Bumped ocean version to ^0.30.6


## 0.1.243 (2025-11-27)


### Improvements

- Bumped ocean version to ^0.30.5


## 0.1.242 (2025-11-26)


### Improvements

- Bumped ocean version to ^0.30.4


## 0.1.241 (2025-11-25)


### Improvements

- Bumped ocean version to ^0.30.3


## 0.1.240 (2025-11-24)


### Improvements

- Bumped ocean version to ^0.30.2


## 0.1.239 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.1


## 0.1.238 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.0


## 0.1.237 (2025-11-23)


### Improvements

- Bumped ocean version to ^0.29.10


## 0.1.236 (2025-11-20)


### Improvements

- Bumped ocean version to ^0.29.9


## 0.1.235 (2025-11-19)


### Improvements

- Bumped ocean version to ^0.29.8


## 0.1.234 (2025-11-18)


### Improvements

- Bumped ocean version to ^0.29.7


## 0.1.233 (2025-11-17)


### Improvements

- Bumped ocean version to ^0.29.6


## 0.1.232 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.5


## 0.1.231 (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.4


## 0.1.230 (2025-11-09)


### Improvements

- Bumped starlette version to 0.49.3
- Bumped aiohttp version to 3.13.2


## 0.1.229 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.3


## 0.1.228 (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.2


## 0.1.227 (2025-11-06)


### Improvements

- Bumped ocean version to ^0.29.1


## 0.1.226 (2025-11-04)


### Improvements

- Bumped ocean version to ^0.29.0


## 0.1.226 (2025-11-03)


### Improvements

- Added unit tests for azure integration


## 0.1.225 (2025-11-02)


### Improvements

- Bumped ocean version to ^0.28.19


## 0.1.224 (2025-10-27)


### Improvements

- Bumped ocean version to ^0.28.18


## 0.1.223 (2025-10-26)


### Improvements

- Bumped ocean version to ^0.28.17


## 0.1.222 (2025-10-21)


### Improvements

- Bumped ocean version to ^0.28.16


## 0.1.221 (2025-10-20)


### Improvements

- Bumped ocean version to ^0.28.15


## 0.1.220 (2025-10-15)


### Improvements

- Bumped ocean version to ^0.28.14


## 0.1.219 (2025-09-30)


### Improvements

- Bumped ocean version to ^0.28.12


## 0.1.218 (2025-09-28)


### Improvements

- Bumped ocean version to ^0.28.11


## 0.1.217 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.9


## 0.1.216 (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.8


## 0.1.215 (2025-09-17)


### Improvements

- Bumped ocean version to ^0.28.7


## 0.1.214 (2025-09-16)


### Improvements

- Bumped ocean version to ^0.28.5


## 0.1.213 (2025-09-10)


### Improvements

- Bumped ocean version to ^0.28.4


## 0.1.212 (2025-09-08)


### Improvements

- Bumped ocean version to ^0.28.3


## 0.1.211 (2025-08-28)


### Improvements

- Bumped ocean version to ^0.28.2


## 0.1.210 (2025-08-27)


### Improvements

- Bumped ocean version to ^0.28.1


## 0.1.209 (2025-08-25)


### Improvements

- Bumped ocean version to ^0.28.0


## 0.1.208 (2025-08-24)


### Improvements

- Bumped ocean version to ^0.27.10


## 0.1.207 (2025-08-20)


### Improvements

- Bumped ocean version to ^0.27.9


## 0.1.206 (2025-08-18)


### Improvements

- Bumped ocean version to ^0.27.8


## 0.1.205 (2025-08-17)


### Improvements

- Bumped ocean version to ^0.27.7


## 0.1.204 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.6


## 0.1.203 (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.5


## 0.1.202 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.3


## 0.1.201 (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.2


## 0.1.200 (2025-08-07)


### Improvements

- Bumped ocean version to ^0.27.1


## 0.1.199 (2025-08-05)


### Improvements

- Bumped ocean version to ^0.27.0


## 0.1.198 (2025-08-04)


### Improvements

- Bumped ocean version to ^0.26.3


## 0.1.197 (2025-08-03)


### Improvements

- Bumped ocean version to ^0.26.2


## 0.1.196 (2025-07-20)


### Improvements

- Bumped ocean version to ^0.26.1


## 0.1.195 (2025-07-16)


### Improvements

- Bumped ocean version to ^0.25.5


## 0.1.194 (2025-07-07)


### Improvements

- Bumped ocean version to ^0.25.0


## 0.1.193 (2025-07-02)


### Improvements

- Bumped ocean version to ^0.24.22


## 0.1.192 (2025-06-30)


### Improvements

- Bumped ocean version to ^0.24.21


## 0.1.191 (2025-06-26)


### Improvements

- Bumped ocean version to ^0.24.20


## 0.1.190 (2025-06-25)


### Improvements

- Bumped ocean version to ^0.24.19


## 0.1.189 (2025-06-24)


### Improvements

- Bumped ocean version to ^0.24.18


## 0.1.188 (2025-06-23)


### Improvements

- Bumped ocean version to ^0.24.17


## 0.1.187 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.16


## 0.1.186 (2025-06-22)


### Improvements

- Upgraded integration requests dependency (#1)


## 0.1.185 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.15


## 0.1.184 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.1.183 (2025-06-22)


### Improvements

- Bumped ocean version to ^0.24.12


## 0.1.182 (2025-06-16)


### Improvements

- Bumped ocean version to ^0.24.11


## 0.1.181 (2025-06-15)


### Improvements

- Bumped ocean version to ^0.24.10


## 0.1.180 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.8


## 0.1.179 (2025-06-11)


### Improvements

- Bumped ocean version to ^0.24.7


## 0.1.178 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.6


## 0.1.177 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.5


## 0.1.176 (2025-06-09)


### Improvements

- Bumped ocean version to ^0.24.4


## 0.1.175 (2025-06-08)


### Improvements

- Bumped ocean version to ^0.24.3


## 0.1.174 (2025-06-04)


### Improvements

- Bumped ocean version to ^0.24.2


## 0.1.173 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.1


## 0.1.172 (2025-06-03)


### Improvements

- Bumped ocean version to ^0.24.0


## 0.1.171 (2025-06-01)


### Improvements

- Bumped ocean version to ^0.23.5


## 0.1.170 (2025-05-29)


### Improvements

- Bumped ocean version to ^0.23.4


## 0.1.169 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.3


## 0.1.168 (2025-05-28)


### Improvements

- Bumped ocean version to ^0.23.2


## 0.1.167 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.1


## 0.1.166 (2025-05-27)


### Improvements

- Bumped ocean version to ^0.23.0


## 0.1.165 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.12


## 0.1.164 (2025-05-26)


### Improvements

- Bumped ocean version to ^0.22.11


## 0.1.163 (2025-05-20)


### Improvements

- Bumped ocean version to ^0.22.10


## 0.1.162 (2025-05-19)


### Improvements

- Bumped ocean version to ^0.22.9


## 0.1.161 (2025-05-15)


### Improvements

- Bumped ocean version to ^0.22.8


## 0.1.160 (2025-05-12)


### Improvements

- Bumped ocean version to ^0.22.7


## 0.1.159 (2025-05-06)


### Improvements

- Bumped ocean version to ^0.22.6


## 0.1.158 (2025-04-27)


### Bug Fixes

- Resolved "h11 accepts some malformed Chunked-Encoding bodies" h11 vulnerability

### Improvements

- Bumped ocean version to ^0.22.5


## 0.1.157 (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.4


## 0.1.156 (2025-04-15)


### Improvements

- Bumped ocean version to ^0.22.3


## 0.1.155 (2025-04-07)


### Improvements

- Bumped ocean version to ^0.22.2


## 0.1.154 (2025-04-03)


### Improvements

- Bumped ocean version to ^0.22.1


## 0.1.153 (2025-03-24)


### Improvements

- Bumped ocean version to ^0.22.0


## 0.1.152 (2025-03-13)


### Improvements

- Bumped ocean version to ^0.21.5


## 0.1.151 (2025-03-12)


### Improvements

- Bumped ocean version to ^0.21.4


## 0.1.150 (2025-03-10)


### Improvements

- Bumped ocean version to ^0.21.3


## 0.1.149 (2025-03-09)


### Improvements

- Bumped ocean version to ^0.21.1


## 0.1.148 (2025-03-03)


### Improvements

- Bumped ocean version to ^0.21.0


## 0.1.147 (2025-02-26)


### Improvements

- Bumped ocean version to ^0.20.4


## 0.1.146 (2025-02-25)


### Improvements

- Bumped ocean version to ^0.20.4


## 0.1.145 (2025-02-24)


### Improvements

- Bumped ocean version to ^0.20.3


## 0.1.144 (2025-02-23)


### Improvements

- Bumped ocean version to ^0.20.2


## 0.1.143 (2025-02-23)


### Improvements

- Bumped ocean version to ^0.20.1


## 0.1.142 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.20.0


## 0.1.141 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.3


## 0.1.140 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.2


## 0.1.139 (2025-02-19)


### Improvements

- Bumped ocean version to ^0.19.1


## 0.1.138 (2025-02-13)


### Improvements

- Bumped cryptography version to ^44.0.1


## 0.1.137 (2025-02-09)


### Improvements

- Bumped ocean version to ^0.18.9


## 0.1.136 (2025-02-04)


### Improvements

- Bumped ocean version to ^0.18.8


## 0.1.135 (2025-01-29)


### Improvements

- Bumped ocean version to ^0.18.6


## 0.1.134 (2025-01-28)


### Improvements

- Bumped ocean version to ^0.18.5


## 0.1.133 (2025-01-23)


### Improvements

- Bumped ocean version to ^0.18.4


## 0.1.132 (2025-01-22)


### Improvements

- Bumped ocean version to ^0.18.3


## 0.1.131 (2025-01-22)


### Improvements

- Bumped ocean version to ^0.18.2


## 0.1.130 (2025-01-21)


### Improvements

- Bumped ocean version to ^0.18.1


## 0.1.129 (2025-01-19)


### Improvements

- Bumped ocean version to ^0.18.0


## 0.1.128 (2025-01-16)


### Improvements

- Bumped ocean version to ^0.17.8


## 0.1.127 (2025-01-15)


### Improvements

- Bumped jinja version to 3.1.5


## 0.1.126 (2025-01-14)


### Bug Fixes

- Fixed the listing of azure subscription resource to use the latest API version `(2023-07-01)` when building url for the next page during paginated response iterations


## 0.1.125 (2025-01-12)


### Improvements

- Bumped ocean version to ^0.17.7


## 0.1.124 (2025-01-08)


### Improvements

- Bumped ocean version to ^0.17.6


## 0.1.123 (2025-01-07)


### Improvements

- Bumped ocean version to ^0.17.5


## 0.1.122 (2025-01-02)


### Improvements

- Bumped ocean version to ^0.17.4


## 0.1.121 (2025-01-02)


### Improvements

- Bumped ocean version to ^0.17.3


## 0.1.120 (2024-12-31)


### Improvements

- Bumped ocean version to ^0.17.2


## 0.1.119 (2024-12-30)


### Improvements

- Added title to the configuration properties


## 0.1.118 (2024-12-26)


### Improvements

- Bumped ocean version to ^0.16.1


## 0.1.117 (2024-12-24)


### Improvements

- Bumped ocean version to ^0.16.0


## 0.1.116 (2024-12-22)


### Improvements

- Bumped ocean version to ^0.15.3


## 0.1.115 (2024-12-16)


### Improvements

- Updated the aiohttp dependency to version 3.11.10, resolving known vulnerability issues with medium severity


## 0.1.114 (2024-12-15)


### Improvements

- Bumped ocean version to ^0.15.2


## 0.1.113 (2024-12-15)


### Improvements

- Bumped ocean version to ^0.15.1


## 0.1.112 (2024-12-12)


### Improvements

- Bumped ocean version to ^0.15.0


## 0.1.111 (2024-12-10)


### Improvements

- Bumped ocean version to ^0.14.7


## 0.1.110 (2024-12-04)


### Improvements

- Bumped ocean version to ^0.14.6


## 0.1.109 (2024-12-04)


### Improvements

- Bumped ocean version to ^0.14.5


## 0.1.108 (2024-11-28)


### Improvements

- Bumped azure-mgmt-resource to `23.2.0` and aiohttp

### Bug Fixes

- Fixed the listing of azure subscription resource to use latest version of the SDK, this fixes the issue where some keys were not being returned in the response


## 0.1.107 (2024-11-25)


### Improvements

- Bumped ocean version to ^0.14.3


## 0.1.106 (2024-11-25)


### Improvements

- Bumped ocean version to ^0.14.2


## 0.1.105 (2024-11-21)


### Improvements

- Bumped ocean version to ^0.14.1


## 0.1.104 (2024-11-12)


### Improvements

- Bumped ocean version to ^0.14.0


## 0.1.103 (2024-11-12)


### Improvements

- Bumped ocean version to ^0.13.1


## 0.1.102 (2024-11-10)


### Improvements

- Bumped ocean version to ^0.13.0


## 0.1.101 (2024-11-10)


### Improvements

- Bumped ocean version to ^0.12.9


## 0.1.100 (2024-11-06)


### Improvements

- Bumped ocean version to ^0.12.8


## 0.1.99 (2024-10-23)


### Improvements

- Bumped ocean version to ^0.12.7


## 0.1.98 (2024-10-22)


### Improvements

- Bumped ocean version to ^0.12.6


## 0.1.97 (2024-10-14)


### Improvements

- Bumped ocean version to ^0.12.4


## 0.1.96 (2024-10-09)


### Improvements

- Bumped ocean version to ^0.12.3


## 0.1.95 (2024-10-08)


### Improvements

- Bumped ocean version to ^0.12.2


## 0.1.94 (2024-10-01)


### Improvements

- Bumped ocean version to ^0.12.1


## 0.1.93 (2024-09-29)


### Improvements

- Bumped ocean version to ^0.11.0


## 0.1.92 (2024-09-22)


### Improvements

- Bumped ocean version to ^0.10.12


## 0.1.91 (2024-09-17)


### Improvements

- Bumped ocean version to ^0.10.11


## 0.1.90 (2024-09-12)


### Improvements

- Bumped ocean version to ^0.10.10 (#1)


## 0.1.89 (2024-09-05)


### Improvements

- Bumped ocean version to ^0.10.9 (#1)


## 0.1.88 (2024-09-04)


### Improvements

- Bumped ocean version to ^0.10.8 (#1)


## 0.1.87 (2024-09-01)


### Improvements

- Bumped ocean version to ^0.10.7 (#1)


## 0.1.86 (2024-08-30)


### Improvements

- Bumped ocean version to ^0.10.5 (#1)


## 0.1.85 (2024-08-28)


### Improvements

- Bumped ocean version to ^0.10.4 (#1)


## 0.1.84 (2024-08-28)


### Improvements

- Bumped ocean version to ^0.10.3 (#1)


## 0.1.83 (2024-08-26)


### Improvements

- Bumped ocean version to ^0.10.2 (#1)


## 0.1.82 (2024-08-26)


### Improvements

- Bumped ocean version to ^0.10.1 (#1)


## 0.1.81 (2024-08-22)


### Improvements

- Bumped ocean version to ^0.10.0 (#1)


## 0.1.80 (2024-08-20)


### Improvements

- Bumped ocean version to ^0.9.14 (#1)


## 0.1.79 (2024-08-13)


### Improvements

- Bumped ocean version to ^0.9.13 (#1)


## 0.1.78 (2024-08-11)


### Improvements

- Bumped ocean version to ^0.9.12 (#1)


## 0.1.77 (2024-08-05)


### Improvements

- Bumped ocean version to ^0.9.11 (#1)


## 0.1.76 (2024-08-04)


### Improvements

- Bumped ocean version to ^0.9.10 (#1)


## 0.1.75 (2024-08-01)


###  Improvements

- Added _target='blank' attribute to spec links to open a new browser tab instead of the current browser.


## 0.1.74 (2024-07-31)


###  Improvements

- Upgraded integration dependencies (#1)


## 0.1.73 (2024-07-31)


###  Improvements

- Bumped ocean version to ^0.9.7 (#1)


## 0.1.72 (2024-07-31)


###  Improvements

- Bumped ocean version to ^0.9.6 (#1)


## 0.1.71 (2024-07-24)


###  Improvements

- Bumped ocean version to ^0.9.5


## 0.1.70 (2024-07-10)


###  Improvements

- Bumped ocean version to ^0.9.4 (#1)


## 0.1.69 (2024-07-09)


###  Improvements

- Bumped ocean version to ^0.9.3 (#1)


## 0.1.68 (2024-07-07)


###  Improvements

- Bumped ocean version to ^0.9.2 (#1)


## 0.1.67 (2024-06-27)


###  Improvements

- Added support for default installation methods ( Helm, docker, githubworkflow and gitlabCI ) to improve ease of use (#1)


## 0.1.66 (2024-06-23)


###  Improvements

- Bumped ocean version to ^0.9.1 (#1)


## 0.1.65 (2024-06-19)


###  Improvements

- Bumped ocean version to ^0.9.0 (#1)


## 0.1.64 (2024-06-16)


###  Improvements

- Updated spec.yaml indication that saas installation is not supported


## 0.1.63 (2024-06-16)


###  Improvements

- Bumped ocean version to ^0.8.0 (#1)


## 0.1.62 (2024-06-13)


###  Improvements

- Bumped ocean version to ^0.7.1 (#1)


## 0.1.61 (2024-06-13)


###  Improvements

- Bumped ocean version to ^0.7.0 (#1)


## 0.1.60 (2024-06-10)


###  Improvements

- Bumped ocean version to ^0.6.0 (#1)


## 0.1.59 (2024-06-05)


###  Improvements

- Bumped ocean version to ^0.5.27 (#1)


## 0.1.58 (2024-06-03)


###  Bug Fixes

- Bump terraform provider version to 0.0.25 (#1)
- Change Service icon to Microservice (#2)


## 0.1.57 (2024-06-03)


###  Improvements

- Bumped ocean version to ^0.5.25 (#1)


## 0.1.56 (2024-06-02)


###  Improvements

- Bumped ocean version to ^0.5.24 (#1)


## 0.1.55 (2024-05-30)


###  Improvements

- Bumped ocean version to ^0.5.23 (#1)
- Updated the base image used in the Dockerfile that is created during integration scaffolding from `python:3.11-slim-buster` to `python:3.11-slim-bookworm`


## 0.1.54 (2024-05-29)


###  Improvements

- Bumped ocean version to ^0.5.22 (#1)


## 0.1.53 (2024-05-26)


###  Improvements

- Bumped ocean version to ^0.5.21 (#1)


## 0.1.52 (2024-05-26)


###  Improvements

- Bumped ocean version to ^0.5.20 (#1)
- Removed the config.yaml file due to unused overrides


## 0.1.51 (2024-05-20)


###  Improvements

- Change default mappings of resources to use actual resource kinds and map them to the new generic cloudResource kind (#1)


## 0.1.50 (2024-05-16)


###  Improvements

- Bumped ocean version to ^0.5.19 (#1)


## 0.1.49 (2024-05-12)


###  Improvements

- Bumped ocean version to ^0.5.18 (#1)


## 0.1.48 (2024-05-01)


###  Improvements

- Bumped ocean version to ^0.5.17 (#1)


## 0.1.47 (2024-05-01)


###  Improvements

- Bumped ocean version to ^0.5.16 (#1)


## 0.1.46 (2024-04-30)


###  Improvements

- Bumped ocean version to ^0.5.15 (#1)


## 0.1.45 (2024-04-24)


###  Improvements

- Bumped ocean version to ^0.5.14 (#1)


## 0.1.44 (2024-04-17)


###  Bug Fixes

- Fixed azure subscription relation in resource group blueprint


## 0.1.43 (2024-04-17)


###  Improvements

- Bumped ocean version to ^0.5.12 (#1)


## 0.1.42 (2024-04-11)


###  Improvements

- Bumped ocean version to ^0.5.11 (#1)


## 0.1.41 (2024-04-10)


###  Bug Fixes

- Fixed blueprints identifiers names and adjusted relations between blueprints


## 0.1.40 (2024-04-10)


###  Improvements

- Bumped ocean version to ^0.5.10 (#1)


## 0.1.39 (2024-04-06)


###  Features

- Added support for multiple azure subscriptions (#1)
- Added generic cloudResource kind (#2)

### Improvements

- Changed default blueprints and mapping to use the new generic cloudResource kind (#3)


## 0.1.38 (2024-04-01)


###  Improvements

- Bumped ocean version to ^0.5.9 (#1)


## 0.1.37 (2024-03-28)


###  Improvements

- Bumped ocean version to ^0.5.8 (#1)


## 0.1.36 (2024-03-27)


###  Improvements

- Added default permissions to match the default resources created (#1)


## 0.1.35 (2024-03-20)


###  Improvements

- Bumped ocean version to ^0.5.7 (#1)


## 0.1.34 (2024-03-17)


###  Improvements

- Bumped ocean version to ^0.5.6 (#1)


## 0.1.33 (2024-03-06)


###  Improvements

- Bumped ocean version to ^0.5.5 (#1)


## 0.1.32 (2024-03-03)


###  Improvements

- Bumped ocean version to ^0.5.4 (#1)


## 0.1.31 (2024-03-03)


###  Improvements

- Bumped ocean version to ^0.5.3 (#1)


## 0.1.30 (2024-02-21)


###  Improvements

- Bumped ocean version to ^0.5.2 (#1)


## 0.1.29 (2024-02-20)


###  Improvements

- Bumped ocean version to ^0.5.1 (#1)


## 0.1.28 (2024-02-18)


###  Improvements

- Bumped ocean version to ^0.5.0 (#1)


## 0.1.27 (2024-01-23)


###  Improvements

- Bumped ocean version to ^0.4.17 (#1)


## 0.1.26 (2024-01-11)


###  Improvements

- Bumped ocean version to ^0.4.16 (#1)


## 0.1.25 (2024-01-07)


###  Improvements

- Bumped ocean version to ^0.4.15 (#1)


## 0.1.24 (2024-01-07)


###  Improvements

- Bumped ocean version to ^0.4.14 (#1)


## 0.1.23 (2024-01-01)


###  Improvements

- Bumped ocean version to ^0.4.13 (#1)


## 0.1.22 (2023-12-25)


###  Improvements

- Fix stale relation identifiers in default blueprints (port-5799)


## 0.1.21 (2023-12-24)


###  Improvements

- Updated default blueprints and config mapping to include integration name as blueprint identifier prefix
- Bumped ocean version to ^0.4.12 (#1)


## 0.1.20 (2023-12-21)


###  Improvements

- Bumped ocean version to ^0.4.11 (#1)


## 0.1.19 (2023-12-21)


###  Improvements

- Bumped ocean version to ^0.4.10 (#1)


## 0.1.18 (2023-12-15)


###  Improvements

- Introduced delete azure resources on delete event "best effort" capability (PORT-5643)


## 0.1.17 (2023-12-14)


###  Improvements

- Bumped ocean version to ^0.4.8 (#1)


## 0.1.16 (2023-12-05)


###  Improvements

- Bumped ocean version to ^0.4.7 (#1)


## 0.1.15 (2023-12-04)


### Improvements

- Bumped ocean version to ^0.4.6 (#1)


## 0.1.14 (2023-11-30)


### Improvements

- Bumped ocean version to ^0.4.5 (#1)


## 0.1.13 (2023-11-29)


### Improvements

- Bumped ocean version to ^0.4.4 (#1)


## 0.1.12 (2023-11-21)


### Improvements

- Bumped ocean version to ^0.4.3 (#1)


## 0.1.11 (2023-11-08)


### Improvements

- Bumped ocean version to ^0.4.2 (#1)


## 0.1.10 (2023-11-03)


### Improvements

- Bumped ocean version to ^0.4.1 (#1)


## 0.1.9 (2023-11-01)


### Improvements

- Bumped ocean version to ^0.4.0 (#1)


## 0.1.8 (2023-10-29)


### Improvements

- Bumped ocean version to 0.3.2 (#1)


## 0.1.7 (2023-09-27)


### Improvements

- Bumped ocean to version 0.3.1 (#1)


## 0.1.6 (2023-09-13)


### Improvements

- Bumped ocean version to 0.3.0 (#1)


## 0.1.5 (2023-08-29)


### Improvements

- Bumped ocean from 0.2.1 to 0.2.3 (PORT-4527)


## 0.1.4 (2023-08-22)


### Bug Fixes

- Added event_grid_system_topic_name and event_grid_event_filter_list to the spec.yaml extra vars (#1)


## 0.1.3 (2023-08-22)


### Bug Fixes

- Fixed subscriptionID description in the spec.yaml


## 0.1.2 (2023-08-21)


### Bug Fixes

- Aligned the deployment method attribute in spec.yaml to our new terraform module architecture


## 0.1.1 (2023-08-20)


### Bug Fixes

- Removed capability to remove port entity on received event of resource deletion
- Changed deployment method to point to full terraform module path


## 0.1.0 (2023-08-13)


### Features

- Added Azure ocean integration [PORT-4351] (#0)
