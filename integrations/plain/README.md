# Plain

Ocean integration that syncs [Plain](https://www.plain.com/) support data into Port.

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/)

#### Develop & improve the integration - [Ocean integration development documentation](https://ocean.getport.io/develop-an-integration/)

## Kinds

| Kind | Plain query | Permission(s) |
|------|-------------|---------------|
| `company` | `companies` | `company:read` |
| `tenant` | `tenants` | `tenant:read` |
| `user` | `users` | `user:read`, `roles:read` |
| `machine-user` | `machineUsers` | `machineUser:read` |
| `customer` | `customers` | `customer:read`, `customerTenantMembership:read` |
| `thread` | `threads` | `thread:read`, `tier:read` |
| `thread-message` | `thread.timelineEntries` | `thread:read`, `timeline:read` |
| `discussion` | `discussions` filtered by thread | `thread:read`, `threadDiscussion:read` |
| `discussion-message` | `discussion.messages` | `thread:read`, `threadDiscussion:read`, `threadDiscussionMessage:read` |

Mappings live in `.port/resources/port-app-config.yml`. Blueprints are `plainCompany`, `plainTenant`, `plainUser`, `plainMachineUser`, `plainCustomer`, `plainThread`, `plainThreadMessage`, `plainDiscussion`, and `plainDiscussionMessage`. A thread `assignee` relation is set only when `assignedTo` is a `User`; a `machineAssignee` relation is set when it is a `MachineUser`. Thread tier is synced as a string property (`.tier.name`), not a separate kind. Machine users sync all by default (including deleted); set `excludeDeleted: true` on the machine-user selector to skip deleted ones at sync time, or keep them and filter in Port with a query such as `.isDeleted == false`. Customer tenants come from `tenantMemberships`. Every kind selector supports `pageSize` (default `100`, max `100`) to control GraphQL list page size for that mapping block; for thread-message, discussion, and discussion-message kinds, `pageSize` also controls how many threads are batched together per GraphQL call. On the thread, thread-message, discussion, and discussion-message selectors, `excludeDoneThreads: true` syncs only `TODO` and `SNOOZED` threads. When it is `false`, optional `threadStatuses` (for example `[TODO, SNOOZED]`) limits which statuses sync; omit it to sync every status. On discussion and discussion-message, `excludeAiDiscussions: true` skips Cursor and agent-session discussions (and their messages) at fetch time; `false` syncs every discussion including AI ones. Each flag is independent. The next resync uses the saved mapping. Thread messages are timeline entries that have text. Discussions are the internal conversations on those threads. A discussion message is related to its discussion and to the parent thread. Slack links and email recipients are stored when Plain sends them.

Create the API key on a Plain machine user (Settings → Machine Users → Add API key). The token looks like `plainApiKey_…`.

## Thread status

Plain's API returns a coarse `status` (`TODO`, `SNOOZED`, `DONE`) and a `statusDetail` union. The Plain UI shows a finer status derived from both. The default thread mapping keeps `status` as is and adds:

| Property | Source |
|----------|--------|
| `uiStatus` | Derived label, as shown in the Plain UI (table below) |
| `statusDetail` | `.statusDetail.__typename`, for example `ThreadStatusDetailNewReply` |
| `statusChangedAt` | `.statusChangedAt.iso8601` |

| `uiStatus` | `status` | `statusDetail.__typename` |
|------------|----------|---------------------------|
| Needs first response | `TODO` | `ThreadStatusDetailCreated` |
| Needs next response | `TODO` | `ThreadStatusDetailNewReply` |
| Investigating | `TODO` | `ThreadStatusDetailInProgress` |
| Close the loop | `TODO` | `ThreadStatusDetailThreadLinkUpdated`, `ThreadStatusDetailThreadDiscussionResolved` (or deprecated `ThreadStatusDetailLinearUpdated`) |
| Waiting for customer | `SNOOZED` | `ThreadStatusDetailWaitingForCustomer` |
| Paused for later | `SNOOZED` | `ThreadStatusDetailWaitingForDuration`, `ThreadStatusDetailWaitingIndefinitely`, or any other snoozed detail |
| Done | `DONE` | `ThreadStatusDetailDoneManuallySet`, `ThreadStatusDetailDoneAutomaticallySet`, or any other done detail |
| Ignored | `DONE` | `ThreadStatusDetailIgnored` |

For a `TODO` thread with a missing, deprecated or unrecognised `statusDetail`, `uiStatus` falls back to `firstOutboundMessageInfo`: no outbound message means "Needs first response", otherwise "Needs next response". Ignored threads have `status: DONE`, so `excludeDoneThreads: true` skips them too. Existing installations keep their saved mapping and blueprint; add the three properties to the `plainThread` blueprint and the thread mapping to start syncing them.

## Install configuration

| Spec name | Required | Default | Purpose |
|-----------|----------|---------|---------|
| `apiToken` | yes | | Bearer token for the GraphQL API |
| `apiUrl` | no | `https://core-api.uk.plain.com/graphql/v1` | GraphQL endpoint |
| `resyncRateLimitReservePercent` | no | `20` | Whole percent (0-90) of Plain's rate limit budget that resync keeps free for live events and actions. Resync requests wait once this share or less remains. Live events and actions are never held back by it. An invalid value falls back to 20 with a warning |
| `webhookSecret` | no | unset | Optional. Not required for webhook registration. When set, verifies `Plain-Request-Signature` on inbound events |

For local runs, set the same values as environment variables, for example `OCEAN__INTEGRATION__CONFIG__API_TOKEN`. See `.env.example`.

## Live events

When the Ocean event listener supports webhooks (for example `POLLING`), set `OCEAN__BASE_URL`. `webhookSecret` is optional and not required for registration; set it to verify inbound signatures. On start the integration creates or updates a Plain webhook target (needs `webhookTarget:create` / `webhookTarget:edit` / `webhookTarget:read`). Listeners that do not process webhooks (for example `ONCE`) skip registration. If the API key cannot create the target, startup still succeeds and inbound events on `{OCEAN__BASE_URL}/integration/webhook` are processed — create the webhook target in Plain yourself.

Live events also work when the integration is hosted by Port (SaaS), with the same `webhookTarget:create`, `webhookTarget:edit`, and `webhookTarget:read` API key scopes.

| Kind | Live-event source |
|------|-------------------|
| `thread` | `thread.thread_*` (created, status, assignment, labels, fields, tenant, locked, …) |
| `customer` | `customer.customer_created` / `updated` / `deleted` / `changed` |
| `thread-message` | Channel/timeline events (`thread.email_received`, `timeline.timeline_entry_changed`, …) |
| `discussion` | `discussion.discussion_created`, `discussion.message_created`, approval events |
| `discussion-message` | `discussion.message_created` |
| `company` | No `company.*` webhooks — refreshed from customer create/update events |
| `tenant` | No `tenant.*` webhooks — refreshed from `thread.thread_tenant_updated` |
| `user` | No `user.*` webhooks — refreshed from `thread.thread_assignment_transitioned` when the assignee is a human user |
| `machine-user` | No `machineUser.*` webhooks — refreshed from `thread.thread_assignment_transitioned` when the assignee is a machine user |

Handlers re-fetch entities via GraphQL before upserting (except customer delete, which uses the payload id).

## Actions

The integration can run these actions from Port self-service actions and workflows. Each action calls a Plain GraphQL mutation. A mutation is resent only when Plain answers 429 (rate limited); Plain rejects rate-limited requests before running them (standard gateway rate limiting). The integration waits for Plain's `retry-after` (or until Plain's reset gives a request back, but at least 2, 4 and then 8 seconds; at most 60 seconds per wait) and resends it, up to 3 times, then fails the run. Each resend is posted to the action run as a warning log, sent in the background so a slow log call doesn't delay the resend. The logs keep their order and don't change the run's status label, and the run waits up to 5 seconds for them before reporting its result, so none is sent after it. Any other failure, such as a 5xx or a timeout, is never retried, because the mutation may have run and a retry could post a duplicate reply or note.

| Action | Plain mutation | Required inputs | API key permission(s) |
|--------|----------------|-----------------|-----------------------|
| `create_thread` | `createThread` | one of `customerId`, `customerEmail`, `customerExternalId` | `thread:create`, `thread:read` (plus `threadField:create`, `threadField:update`, `threadFieldSchema:read` when `threadFields` is set) |
| `reply_to_thread` | `replyToThread` | `threadId`, `textContent` | `thread:reply` |
| `add_thread_note` | `createNote` | `threadId`, `text` or `markdown` | `note:create`; also `thread:read` and `customer:read` when `customerId` is omitted |
| `mark_thread_done` | `markThreadAsDone` | `threadId` | `thread:setStatus`, `thread:read` |
| `mark_thread_todo` | `markThreadAsTodo` | `threadId` | `thread:setStatus`, `thread:read` |
| `assign_thread` | `assignThread` | `threadId`, one of `userId`, `machineUserId` | `thread:assign`, `thread:read` |
| `unassign_thread` | `unassignThread` | `threadId` | `thread:unassign` |
| `change_thread_priority` | `changeThreadPriority` | `threadId`, `priority` (0 urgent, 1 high, 2 normal, 3 low) | `thread:setPriority` |
| `add_thread_labels` | `addLabels` | `threadId`, `labelTypeIds` | `label:create` |
| `set_thread_fields` | `bulkUpsertThreadFields` | `threadId`, `fields` (`{ key: value }`, up to 25) | `threadField:create`, `threadField:update`, `threadFieldSchema:read` |
| `send_discussion_message` | `sendDiscussionMessage` | `discussionId`, `markdownContent` | `threadDiscussionMessage:create` |

These write permissions are optional. Read-only installations keep syncing, and the connection probe does not check them. When a run lacks a permission, Plain reports which one and the run fails with that message. Plain reports one missing permission at a time, so a further one may appear after the first is granted.

`set_thread_fields` and `create_thread` (`threadFields`) read the workspace's thread field schemas (`threadFieldSchema:read`) to find each field's type, so values are sent as the right type: `STRING`, `ENUM` (must match an allowed option), `BOOL`, `NUMBER`, `CURRENCY` and `DATE` (ISO 8601). Unknown keys fail the run before anything is written, and clearing a field is not supported.

Field keys are the schema `key` (for example `escalated`), not the display label (`Escalated`). Setting a field needs both `threadField:create` and `threadField:update` on the API key, plus `threadFieldSchema:read` for the schema lookup. Without them the run fails with `Insufficient permissions, missing "threadField:create"` (or the next missing permission).
`reply_to_thread` and `send_discussion_message` send messages to customers or external channels (email, Slack, Cursor, agent sessions). Use them deliberately.

Syncs, live events and actions share one Plain API rate limit per API key. Plain sends `x-ratelimit-limit`, `x-ratelimit-remaining` and `x-ratelimit-reset` on every response, and the integration uses Ocean's rate limiter with them:

- **Shared rate limiter (Redis).** When Ocean's centralized rate limiter is available, every pod (resync, live events, actions) publishes Plain's headers to one shared pool and waits on it before each request, including action mutations, so they coordinate across pods. A full resync backs off once `resyncRateLimitReservePercent` (default 20%) or less of the budget remains. It resumes at Plain's reset time rather than once 70% is back; the next response refreshes the shared status, so a resync that is still below the reserve pauses again. Live events and actions wait only when the budget is used up. A 429 on any request, mutations included, makes every pod wait until Plain's `retry-after`, or without it until just after Plain's reset time, for at most about a minute (Plain's window). Ocean's default one-minute block applies when neither is known or the reset is already in the past.
- **Local fallback.** Without the shared limiter, the integration tracks the headers in the process (a response without them counts as one request against the last known value while the usage it saw has not fully faded). Plain counts usage in full for the clock minute it was made in, then fades it out evenly over the next minute, so `x-ratelimit-reset` is where the fade starts and the full budget is back 60 seconds later; the integration estimates that fade. Resync requests start waiting when less than `resyncRateLimitReservePercent` of the budget remains and then wait until 70% is back (or the configured percent, if higher). A new action run waits only when the budget is used up.

Live events never wait on the reserve; when Plain still answers 429 after the HTTP retries, the live event is retried after Plain's `retry-after` (or, without one, once the budget has recovered), up to 3 times, instead of being dropped. An action's mutation that gets a 429 is resent after waiting, up to 3 times; other failures are never retried.

Actions return their result as the node output when run from a workflow (for example `threadId`, `noteId`, `messageId`).

## Connection probe

Run `ocean probe` (or `python debug_probe.py`) with the same env as a normal run to verify the API token and per-kind permissions without a full resync. The probe calls Plain's `myPermissions` query and compares the granted permissions to each kind's required set above.

## Limitations

- Live events need an event listener that processes webhooks and a reachable `OCEAN__BASE_URL`.
- Plain does not emit dedicated company/tenant/user webhooks; those kinds update only when related thread/customer events fire.
- Only the UK GraphQL host is known to resolve. `apiUrl` is an override if Plain adds another region.
- Customer tenants come from the first page of `tenantMemberships` (at most 100). That selection needs `customerTenantMembership:read` in addition to `customer:read`.
- The user query selects `role`, which needs `roles:read` in addition to `user:read`.
- Thread messages come from `thread.timelineEntries`, which needs `timeline:read` in addition to `thread:read`.
- Thread tier is selected as nested `tier { id name }` and mapped to a string. That nested field needs `tier:read` in addition to `thread:read`.
- Discussions are loaded per thread with `discussions(filters: { threadIds })`. Messages are `discussion.messages`. Those need `threadDiscussion:read` and `threadDiscussionMessage:read`.
- AI/agent discussions use Cursor and agent-session channel types. Set `excludeAiDiscussions: true` on the discussion and discussion-message selectors to skip them during resync and live events.
- A missing Plain permission fails that kind and logs the permission name. The other kinds still sync.
- Company fields are `id`, `name`, and `domainName`. Company has no `externalId`.
- A thread assignee is a `User`, `MachineUser`, or `System`. Human assignees map to `assignee` (`plainUser`); machine assignees map to `machineAssignee` (`plainMachineUser`). `assigneeType` stores `__typename`.
- Machine-user list/get needs `machineUser:read` on the API key.
- HTTP failures (including a missing token) raise before GraphQL parsing. A GraphQL `errors` array fails the sync instead of yielding an empty page.
