# Plain

Ocean integration that syncs [Plain](https://www.plain.com/) support data into Port.

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/)

#### Develop & improve the integration - [Ocean integration development documentation](https://ocean.getport.io/develop-an-integration/)

## Kinds

| Kind | Plain query | Permission(s) |
|------|-------------|---------------|
| `account` | `accounts` | `account:read`, `accountField:read`, `tier:read` |
| `user` | `users` | `user:read`, `roles:read` |
| `machine-user` | `machineUsers` | `machineUser:read` |
| `customer` | `customers` | `customer:read`, `customerAccountMembership:read`, `account:read` |
| `thread` | `threads` | `thread:read`, `tier:read`, `account:read` (plus `threadLink:read` when `includeLinks` is true) |
| `thread-message` | `thread.timelineEntries` | `thread:read`, `timeline:read` |
| `discussion` | `discussions` filtered by thread | `thread:read`, `threadDiscussion:read` |
| `discussion-message` | `discussion.messages` | `thread:read`, `threadDiscussion:read`, `threadDiscussionMessage:read` |

Mappings live in `.port/resources/port-app-config.yml`. Blueprints are `plainAccount`, `plainUser`, `plainMachineUser`, `plainCustomer`, `plainThread`, `plainThreadMessage`, `plainDiscussion`, and `plainDiscussionMessage`. A thread `assignee` relation is set only when `assignedTo` is a `User`; a `machineAssignee` relation is set when it is a `MachineUser`. Thread tier is synced as a string property (`.tier.name`), not a separate kind. Machine users sync all by default (including deleted); set `excludeDeleted: true` on the machine-user selector to skip deleted ones at sync time, or keep them and filter in Port with a query such as `.isDeleted == false`. Customer accounts come from `accountMemberships`, and a thread's account from `account`. Every kind selector supports `pageSize` (default `100`, max `100`) to control GraphQL list page size for that mapping block; for thread-message, discussion, and discussion-message kinds, `pageSize` also controls how many threads are batched together per GraphQL call. On the thread, thread-message, discussion, and discussion-message selectors, `excludeDoneThreads: true` syncs only `TODO` and `SNOOZED` threads. When it is `false`, optional `threadStatuses` (for example `[TODO, SNOOZED]`) limits which statuses sync; omit it to sync every status. On discussion and discussion-message, `excludeAiDiscussions: true` skips Cursor and agent-session discussions (and their messages) at fetch time; `false` syncs every discussion including AI ones. Each flag is independent. The next resync uses the saved mapping. Thread messages are timeline entries that have text. Discussions are the internal conversations on those threads. A discussion message is related to its discussion and to the parent thread. Slack links and email recipients are stored when Plain sends them.

### Accounts

The `account` kind replaces the old `tenant` kind: Plain renamed tenants to accounts and deprecated the `tenants` API. An account has a `source` (`HUBSPOT`, `SALESFORCE`, `ATTIO`, `API` or `EMAIL_DOMAIN` for accounts Plain creates from customer email domains), its domains, its tier and its fields.

Account fields are the values synced from the account's source (for example HubSpot properties such as `lifecyclestage`) or set through the API. They are synced as one `fields` object keyed by Plain's external field ID, and only the fields an account actually has are present, for example `{"lifecyclestage": "Customer", "hs_object_id": 123}`. Map individual values in the mapping with `.fields.lifecyclestage`. Dates are ISO 8601 strings, and user and account references are lists of Plain IDs.

The account selector supports, besides `pageSize`:

| Option | Meaning |
|--------|---------|
| `sources` | Sync only accounts from these sources, for example `[HUBSPOT]`. Unset syncs every source. |
| `fieldIds` | Keep only these field IDs in `fields`. Unset keeps all of them. Use it to leave out noise such as `hs_object_id`. |

`logoUrl` is not synced because Plain's logo URLs carry a token in the query string. The `isDeleted` filter of Plain's accounts query made no difference when tried, so it is not used; deleted accounts leave Port through their `account.account_deleted` event.

**Migrating from `tenant`:** rename `kind: tenant` to `kind: account` and point it at the `plainAccount` blueprint (replacing `plainTenant`). The customer relation `tenants` is now `accounts`, and the thread relation `tenant` is now `account`. Existing `plainTenant` entities are not removed automatically; delete them in Port once the account kind is syncing. The API key needs `account:read`, `accountField:read` (for the field values) and `tier:read` for the account kind. Threads also need `account:read`, and customers need `customerAccountMembership:read` (instead of `customerTenantMembership:read`) and `account:read`. The permission probe checks these for every kind in your mapping. Plain's own docs still list these under the old tenant names (`tenant:read`), but the API checks the `account:*` names.


Create the API key on a Plain machine user (Settings → Machine Users → Add API key). The token looks like `plainApiKey_…`.

### Thread URL and workspace

Every thread carries `url`, the link to the thread in Plain, and `workspace` (`id` and `name`), the Plain workspace the API key belongs to. The default mapping stores them as the `url`, `workspaceId` and `workspaceName` properties of `plainThread`. The workspace helps when several installations sync different Plain workspaces into the same Port organization.

The workspace is read once per process with Plain's `myWorkspace` query, so the cost is one extra request. If that request fails, for example because of a missing permission, a warning is logged and threads are synced with an empty workspace.

### Thread links (optional)

Set `includeLinks: true` on the `thread` selector to fetch the issues and threads linked to each thread, such as Jira or Linear issues. Each thread then has a `links` list with up to 25 entries. Each entry has `id`, `sourceType` (for example `jira_issue`, `linear_issue`, `plain_thread`), `sourceId`, `title`, `url`, `status` and `linkType` (for example `RELATED_TO`, or `MERGED_INTO` for a merged thread). It is off by default, the default mapping and the `plainThread` blueprint do not use it, and it needs the `threadLink:read` permission in addition to `thread:read`. Without the flag the thread query is unchanged and no link permission is needed.

To use it, add a property such as `links` (array) to the `plainThread` blueprint and map it, for example:

```yaml
- kind: thread
  selector:
    query: "true"
    includeLinks: true
  port:
    entity:
      mappings:
        properties:
          links: '[.links[]? | select(.sourceType == "jira_issue") | .url]'
```

For Jira, `sourceId` is Jira's internal numeric id; the readable issue key is the last part of the `url` (`.url | split("/") | last`). Links are fetched only for the first 25 per thread; a warning is logged when a thread has more. Live thread events refetch the thread with its links, but Plain may not emit an event when only a link changes, in which case the change appears on the next resync or the next thread event.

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
| `actionsApiToken` | no | unset | Optional second API key used only for integration actions. When unset, `apiToken` is used for actions too, and nothing changes. Stored as a secret in SaaS |
| `apiUrl` | no | `https://core-api.uk.plain.com/graphql/v1` | GraphQL endpoint |
| `webhookSecret` | no | unset | Optional. Not required for webhook registration. When set, verifies `Plain-Request-Signature` on inbound events |

For local runs, set the same values as environment variables, for example `OCEAN__INTEGRATION__CONFIG__API_TOKEN`. See `.env.example`.

## Live events

When the Ocean event listener supports webhooks (for example `POLLING`), set `OCEAN__BASE_URL`. `webhookSecret` is optional and not required for registration; set it to verify inbound signatures. On start the integration creates or updates a Plain webhook target (needs `webhookTarget:create` / `webhookTarget:edit` / `webhookTarget:read`). Listeners that do not process webhooks (for example `ONCE`) skip registration. If the API key cannot create the target, startup still succeeds and inbound events on `{OCEAN__BASE_URL}/integration/webhook` are processed — create the webhook target in Plain yourself.

Live events also work when the integration is hosted by Port (SaaS), with the same `webhookTarget:create`, `webhookTarget:edit`, and `webhookTarget:read` API key scopes.

| Kind | Live-event source |
|------|-------------------|
| `thread` | `thread.thread_*` (created, status, assignment, labels, fields, account (`thread_tenant_updated`), locked, …) |
| `customer` | `customer.customer_created` / `updated` / `deleted` / `changed`, and `account.account_membership_changed` (a customer joined or left an account) |
| `thread-message` | Channel/timeline events (`thread.email_received`, `timeline.timeline_entry_changed`, …) |
| `discussion` | `discussion.discussion_created`, `discussion.message_created`, approval events |
| `discussion-message` | `discussion.message_created` |
| `account` | `account.account_created` / `updated` / `deleted` and `account.account_field_created` / `updated` / `deleted`. The account is re-fetched before upserting (event payloads lack the tier and the other fields), and a burst of events for one account is served by a single fetch. |
| `user` | No `user.*` webhooks — refreshed from `thread.thread_assignment_transitioned` when the assignee is a human user |
| `machine-user` | No `machineUser.*` webhooks — refreshed from `thread.thread_assignment_transitioned` when the assignee is a machine user |

Handlers re-fetch entities via GraphQL before upserting (except customer delete, which uses the payload id).

## Actions

The integration can run these actions from Port self-service actions and workflows. Each action calls a Plain GraphQL mutation. A mutation is resent only when Plain answers 429 (rate limited); Plain rejects rate-limited requests before running them (standard gateway rate limiting). The integration waits for Plain's `retry-after` (or 2, 4 and then 8 seconds without one; at most 60 seconds per wait) and resends it, up to 3 times, then fails the run. Each resend is posted to the action run as a warning log, sent in the background so a slow log call doesn't delay the resend. The logs keep their order and don't change the run's status label, and the run waits up to 5 seconds for them before reporting its result, so none is sent after it. Any other failure, such as a 5xx or a timeout, is never retried, because the mutation may have run and a retry could post a duplicate reply or note.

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
| `send_discussion_message` | `sendDiscussionMessage` | `markdownContent`, and one of `discussionId`, `threadId` | `threadDiscussionMessage:create` (plus `thread:read`, `threadDiscussion:read` with `threadId`) |
| `link_thread` | `createThreadLink` | `threadId`, plus exactly one target: `jiraIssueId`, `linearIssueId` with `linearIssueUrl`, `plainThreadId` (optional `linkType`), `plainTaskId`, or `sourceId` with `sourceType` | `threadLink:create` |
| `mark_customer_as_spam` | `markCustomerAsSpam` | one of `customerId`, `threadId` | `customer:markSpam` (plus `thread:read` with `threadId`) |

These write permissions go on the API key that runs actions: `actionsApiToken` when it is set, otherwise `apiToken`. With a separate `actionsApiToken`, `apiToken` can stay read-only and the actions key needs only the permissions above. Syncs, live events and webhook setup always use `apiToken`. Both keys draw from the same per-workspace Plain rate limit.

These write permissions are optional. Read-only installations keep syncing, and the connection probe does not check them. When a run lacks a permission, Plain reports which one and the run fails with that message. Plain reports one missing permission at a time, so a further one may appear after the first is granted.

`set_thread_fields` and `create_thread` (`threadFields`) read the workspace's thread field schemas (`threadFieldSchema:read`) to find each field's type, so values are sent as the right type: `STRING`, `ENUM` (must match an allowed option), `BOOL`, `NUMBER`, `CURRENCY` and `DATE` (ISO 8601). Unknown keys fail the run before anything is written, and clearing a field is not supported.

Field keys are the schema `key` (for example `escalated`), not the display label (`Escalated`). Setting a field needs both `threadField:create` and `threadField:update` on the API key, plus `threadFieldSchema:read` for the schema lookup. Without them the run fails with `Insufficient permissions, missing "threadField:create"` (or the next missing permission).
`send_discussion_message` with `threadId` sends the message to every **open Slack** discussion on the thread, oldest first, one request each. Email, Cursor and agent-session discussions and resolved discussions are skipped. A thread with none succeeds with "nothing was sent". A sent message can't be recalled, so when something goes wrong the run fails and lists every discussion in one group:
- **Sent:** the message was delivered.
- **Not delivered:** Plain rejected the request, so it is safe to retry those with `discussionId`.
- **Unsure:** the request may have been applied (a timeout or a 5xx), so check Slack before retrying those, to avoid posting twice.
- **Not attempted:** the run stopped early, because Plain kept rate limiting after the retries, the API key lacks a permission, or an unexpected error occurred.

Other discussions are still messaged after an individual rejection or a 5xx. Re-running the whole action sends to every open discussion again, so retry by `discussionId`.

`link_thread` links a thread to an external entity. Plain has no update for links, so the action creates the link, and linking again to the same entity with the same type returns the existing link, which makes it safe to repeat. If the thread is already linked to that entity with a different link type, the run fails with a clear message, because Plain cannot change a link's type. For Jira, pass Jira's internal numeric issue ID (for example `105477`), not the readable key (`PORT-19000`). `linkType` (`RELATED_TO`, the default, or `MERGED_INTO`) applies only to `plainThreadId`; `MERGED_INTO` merges the thread into the other one and marks it done. The generic `sourceId` and `sourceType` form needs that issue tracker (for example GitHub) connected to the Plain workspace.

`mark_customer_as_spam` hides the customer's threads from the inbox and metrics. Plain rejects marking a customer that is already marked (`customer_already_marked_as_spam`); the action treats that as success, reports `alreadyMarkedAsSpam: true` in its output, and is safe to repeat. With `threadId` the customer is looked up from the thread.

`reply_to_thread` and `send_discussion_message` send messages to customers or external channels (email, Slack, Cursor, agent sessions). Use them deliberately.

Syncs, live events and actions share one Plain API rate limit per workspace, also when actions use their own `actionsApiToken`. Plain sends `x-ratelimit-limit`, `x-ratelimit-remaining` and `x-ratelimit-reset` on every response, and the integration uses Ocean's rate limiter with them:

- **Shared rate limiter (Redis).** When Ocean's centralized rate limiter is available, every pod (resync, live events, actions) publishes Plain's headers to one shared pool and waits on it before each request, including action mutations, with Ocean's default thresholds. A 429 on any request makes every pod wait for Ocean's default block period.
- **Without the shared limiter** nothing paces requests in the integration; the HTTP transport's own retries still apply.

When Plain still answers 429 after the HTTP retries, the live event is retried after Plain's `retry-after` (or Ocean's backoff without one), up to 3 times, instead of being dropped. An action's mutation that gets a 429 is resent after waiting, up to 3 times; other failures are never retried.

Actions return their result as the node output when run from a workflow (for example `threadId`, `noteId`, `messageId`).

## Connection probe

Run `ocean probe` (or `python debug_probe.py`) with the same env as a normal run to verify the API token and per-kind permissions without a full resync. The probe calls Plain's `myPermissions` query and compares the granted permissions to each kind's required set above.

## Limitations

- Live events need an event listener that processes webhooks and a reachable `OCEAN__BASE_URL`.
- Plain does not emit dedicated user or machine-user webhooks; those kinds update only when related thread events fire.
- Account events are delivered by webhook target version `2026-10-06` or later. The integration registers its target on `2026-10-26`; a webhook target you create yourself must use the same version to receive them.
- Only the UK GraphQL host is known to resolve. `apiUrl` is an override if Plain adds another region.
- Customer accounts come from the first page of `accountMemberships` (at most 100). That selection needs `customerAccountMembership:read` in addition to `customer:read`.
- The user query selects `role`, which needs `roles:read` in addition to `user:read`.
- Thread messages come from `thread.timelineEntries`, which needs `timeline:read` in addition to `thread:read`.
- Thread tier is selected as nested `tier { id name }` and mapped to a string. That nested field needs `tier:read` in addition to `thread:read`.
- Discussions are loaded per thread with `discussions(filters: { threadIds })`. Messages are `discussion.messages`. Those need `threadDiscussion:read` and `threadDiscussionMessage:read`.
- AI/agent discussions use Cursor and agent-session channel types. Set `excludeAiDiscussions: true` on the discussion and discussion-message selectors to skip them during resync and live events.
- A missing Plain permission fails that kind and logs the permission name. The other kinds still sync.
- A thread assignee is a `User`, `MachineUser`, or `System`. Human assignees map to `assignee` (`plainUser`); machine assignees map to `machineAssignee` (`plainMachineUser`). `assigneeType` stores `__typename`.
- Machine-user list/get needs `machineUser:read` on the API key.
- HTTP failures (including a missing token) raise before GraphQL parsing. A GraphQL `errors` array fails the sync instead of yielding an empty page.
