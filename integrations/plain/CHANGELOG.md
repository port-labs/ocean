# Changelog - Ocean - plain

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 2.5.4-beta (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 2.5.3-beta (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 2.5.2-beta (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 2.5.1-beta (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 2.5.0-beta (2026-12-28)


### Features

- Added the thread URL to threads, and to the default thread mapping and blueprint


## 2.4.4-beta (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 2.4.3-beta (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 2.4.2-beta (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 2.4.1-beta (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 2.4.0-beta (2026-12-24)


### Features

- Added a mark_customer_as_spam action, and a threadId input on send_discussion_message that sends the message to every open Slack discussion of a thread


## 2.3.0-beta (2026-12-24)


### Features

- >-
    Added a link_thread action that links a Plain thread to a Jira or Linear issue, another Plain thread, a Plain task, or a generic issue tracker entity. Plain has no update for links, so the action creates the link and returns the existing one when the same link already exists; linking to the same entity with a different link type fails with a clear message. It needs the threadLink:create API key permission, which is optional like the other action permissions.


## 2.2.0-beta (2026-12-24)


### Features

- Added an optional actionsApiToken setting, a second Plain API key used only for integration actions. When it is not set, apiToken is used for actions as before


## 2.1.2-beta (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 2.1.1-beta (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 2.1.0-beta (2026-12-24)


### Features

- >-
    Added an optional `includeLinks` selector option on the thread kind. When it is set to true, each thread gets a `links` list (up to 25 entries) with the Jira, Linear and other issues and threads linked to it, including their `sourceType`, `sourceId`, `title`, `url`, `status` and `linkType`. It is off by default, is not part of the default mapping, and needs the `threadLink:read` API key permission when enabled.


## 2.0.6-beta (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 2.0.5-beta (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 2.0.4-beta (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 2.0.3-beta (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 2.0.2-beta (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 2.0.1-beta (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 2.0.0-beta (2026-12-16)


### Breaking Changes

- >-
    Removed the company kind, because Plain's companies are its accounts and the company API is going away (it already answers 403 for some API keys). Use the account kind instead. The company kind, the plainCompany blueprint and the customer company relation are no longer part of the integration. To migrate, remove `kind: company` from the mapping and the `company` relation from the customer mapping. Existing plainCompany entities are not deleted automatically.


## 1.0.4-beta (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 1.0.3-beta (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 1.0.2-beta (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 1.0.1-beta (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 1.0.0-beta (2026-12-09)


### Breaking Changes

- >-
    Replaced the tenant kind with a new account kind, because Plain renamed tenants to accounts and deprecated the tenants API. The account kind syncs the account's source (for example HubSpot), domains, tier and the account fields synced from its source as a `fields` object, and supports the `sources` and `fieldIds` selector options. Accounts update live from Plain's account events, and the webhook target now uses version 2026-10-26. To migrate, rename `kind: tenant` to `kind: account` and use the new `plainAccount` blueprint; the customer relation `tenants` is now `accounts` and the thread relation `tenant` is now `account`. The API key needs `account:read`, `accountField:read` and `tier:read` for the account kind, threads also need `account:read`, and customers need `customerAccountMembership:read` (instead of `customerTenantMembership:read`) and `account:read`; the permission probe checks them. Existing `plainTenant` entities are not deleted automatically.


## 0.6.1-beta (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.6.0-beta (2026-12-09)


### Features

- Coordinate Plain's API rate limit across resync, live events and actions (including action mutations) using Ocean's shared rate limiter, fed by Plain's x-ratelimit-* response headers. Ocean's default thresholds apply. A live event that still gets a 429 after the HTTP retries is retried after Plain's retry-after. An action whose mutation gets a 429 now waits for Plain's retry-after (or 2, 4 and 8 seconds without one) and resends it, up to 3 times, instead of failing at once; other failures are still never retried.


## 0.5.4-beta (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.5.3-beta (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.5.2-beta (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.5.1-beta (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.5.0-beta (2026-12-08)


### Features

- Added integration actions - create_thread, reply_to_thread, add_thread_note, mark_thread_done, mark_thread_todo, assign_thread, unassign_thread, change_thread_priority, add_thread_labels, set_thread_fields and send_discussion_message. Actions need write permissions on the API key, which stay optional so existing read-only installations keep working.


## 0.4.4-beta (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.4.3-beta (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.4.2-beta (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.4.1-beta (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.4.0-beta (2026-11-29)


### Features

- >-
    Add `uiStatus`, `statusDetail` and `statusChangedAt` to the thread kind. `uiStatus` holds the
    thread status as shown in the Plain UI (Needs first response, Needs next response, Investigating,
    Close the loop, Waiting for customer, Paused for later, Done, Ignored). The raw `status`
    property is unchanged.


## 0.3.15-beta (2026-11-29)


### Improvements

- >-
    Batch per-thread fetches for thread-message, discussion and discussion-message kinds:
    one call per thread becomes one call per batch of up to 100 threads.


## 0.3.14-beta (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.3.13-beta (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.3.12-beta (2026-11-26)


### Improvements

- Declare Hosted-by-Port SaaS live events in the integration spec so the live events control appears in integration settings.


## 0.3.11-beta (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.3.10-beta (2026-11-24)


### Bug Fixes

- Fetch the value of DATE thread fields (`dateValue.iso8601`) and include it in the default thread `fields` mapping.


## 0.3.9-beta (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.3.8-beta (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.3.7-beta (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.3.6-beta (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.3.5-beta (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.3.4-beta (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.3.3-beta (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.3.2-beta (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.3.1-beta (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.3.0-beta (2026-11-17)


### Improvements

- |
    Improved error handling for test connection and webhook setup:
- Test connection now fails immediately on HTTP 401 (Unauthorized) with exactly one request instead of retrying ~10 times
- Test connection detects SSL/TLS certificate errors and provides clear messaging about secure connection issues
- Blocked IP addresses (from network security policy) are treated as test connection failures with clear messaging, not internal errors
- Webhook registration now logs a warning instead of crashing when Plain API cannot be reached
- Note: Resync and webhook calls continue to use normal retry behavior including for SSL errors


## 0.2.16-beta (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.2.15-beta (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.2.14-beta (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.2.13-beta (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.2.12-beta (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.2.11-beta (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.2.10-beta (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.2.9-beta (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.2.8-beta (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.2.7-beta (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.2.6-beta (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.2.5-beta (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.2.4-beta (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.2.3-beta (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.2.2-beta (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.2.1-beta (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.2.0-beta (2026-10-26)


### Features

- Add a connection probe that verifies Plain API authentication and per-kind permissions via myPermissions


## 0.1.15-beta (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.1.14-beta (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.1.13-beta (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.1.12-beta (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.1.11-beta (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.1.10-beta (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.1.9-beta (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.1.8-beta (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.1.7-beta (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.1.6-beta (2026-10-20)


### Improvements

- Enabled formMappingEnabled flag
- Converted `.port/spec.yaml` to `.port/spec.json` and added `title` and `docs`


## 0.1.5-beta (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.1.4-beta (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.1.3-beta (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.1.2-beta (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.1.1-beta (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.1.0-beta (2026-10-06)


### Features

- Added Plain Ocean integration with resync for companies, tenants, users, machine users, customers, threads, thread messages, discussions, and discussion messages
- Added selector flags for page size, excluding done threads, optional thread statuses, deleted machine users, and AI/agent-session discussions
- Added live events gated by the Ocean event listener (`should_process_webhooks`), with webhook registration that continues startup when the API key cannot create the target
- Opted GraphQL POSTs into Ocean RetryTransport so Plain 429s wait instead of failing the kind
