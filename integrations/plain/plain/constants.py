WEBHOOK_PATH_SUFFIX = "/integration/webhook"
WEBHOOK_NAME = "Port-Ocean-Events-Webhook"
WEBHOOK_TARGET_VERSION = "2026-09-11"
SIGNATURE_HEADER = "plain-request-signature"
TIMELINE_NESTED_PAGE_SIZE = 50
# Share of the rate limit budget (x-ratelimit-limit) that must stay free.
# Resync requests back off once less than this remains, which keeps the rest for
# live events and actions. Configurable with resyncRateLimitReservePercent; this
# is its default.
RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC = 0.2
# Actions keep no reserve: a new action run waits only when the budget is used
# up (the quota the resync reserve leaves free is for them).
RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS = 0.0
# Highest configurable resync share. Above it a resync would wait for almost the
# whole budget every time.
MAX_RESYNC_RATE_LIMIT_RESERVE_PERCENT = 90
# Without the centralized limiter, a waiting resync waits until this share of
# the budget is back (not just back above its trigger), so it does not stop
# again after a few requests.
RATE_LIMIT_RESUME_FRACTION_FOR_RESYNC = 0.7
# Redis pool for Plain's GraphQL API quota (one quota per API key).
RATE_LIMIT_POOL = "graphql"
# Plain counts usage in full for the clock minute it was made in, then fades it
# out linearly over the next minute; the budget is whole again after that.
RATE_LIMIT_FADE_SECONDS = 60.0
# Plain's counting can be off by a request or two, so wait a little extra.
RATE_LIMIT_RECOVERY_MARGIN_SECONDS = 1.0
# Longest a live event waits before retrying after a 429 (one rate-limit window).
MAX_LIVE_EVENT_RETRY_DELAY_SECONDS = 60.0
# Plain rejects rate-limited requests before running them (standard gateway
# rate limiting), so a mutation that gets a 429 is resent after waiting, up to
# this many times. Other failures are never resent: the mutation
# may have run.
MUTATION_RATE_LIMIT_MAX_RETRIES = 3
# Longest single wait before resending a mutation (one rate-limit window).
MAX_MUTATION_RETRY_WAIT_SECONDS = 60.0
# Longest the shared pool is blocked after a 429: one Plain window (the longest
# single mutation wait) plus the margin. Guards against a far-future reset or a
# huge retry-after holding every pod back; a still-limited pool is blocked again
# by the next 429.
MAX_POOL_BLOCK_SECONDS = (
    MAX_MUTATION_RETRY_WAIT_SECONDS + RATE_LIMIT_RECOVERY_MARGIN_SECONDS
)
# Wait before resending when Plain gave neither retry-after nor usable quota
# headers; doubled on every retry.
MUTATION_RETRY_FALLBACK_WAIT_SECONDS = 2.0

# Canonical event types from Plain webhook schema 2026-09-11.
THREAD_UPSERT_EVENTS = frozenset(
    {
        "thread.thread_created",
        "thread.thread_status_transitioned",
        "thread.thread_assignment_transitioned",
        "thread.thread_labels_changed",
        "thread.thread_priority_changed",
        "thread.thread_field_created",
        "thread.thread_field_updated",
        "thread.thread_field_deleted",
        "thread.thread_tenant_updated",
        "thread.thread_locked",
    }
)

THREAD_MESSAGE_EVENTS = frozenset(
    {
        "timeline.timeline_entry_changed",
        "thread.email_received",
        "thread.email_sent",
        "thread.chat_received",
        "thread.chat_sent",
        "thread.slack_message_received",
        "thread.slack_message_sent",
        "thread.slack_message_updated",
        "thread.discord_message_received",
        "thread.discord_message_sent",
        "thread.discord_message_updated",
        "thread.ms_teams_message_received",
        "thread.ms_teams_message_sent",
        "thread.note_created",
        "thread.note_mention_created",
    }
)

CUSTOMER_UPSERT_EVENTS = frozenset(
    {
        "customer.customer_created",
        "customer.customer_updated",
        "customer.customer_changed",
    }
)
CUSTOMER_DELETE_EVENTS = frozenset({"customer.customer_deleted"})
CUSTOMER_EVENTS = CUSTOMER_UPSERT_EVENTS | CUSTOMER_DELETE_EVENTS

DISCUSSION_EVENTS = frozenset(
    {
        "discussion.discussion_created",
        "discussion.message_created",
        "discussion.tool_call_approval_requested",
        "discussion.tool_call_approval_resolved",
    }
)
DISCUSSION_MESSAGE_EVENTS = frozenset({"discussion.message_created"})

COMPANY_EVENTS = CUSTOMER_UPSERT_EVENTS
TENANT_EVENTS = frozenset({"thread.thread_tenant_updated"})
USER_EVENTS = frozenset({"thread.thread_assignment_transitioned"})
MACHINE_USER_EVENTS = frozenset({"thread.thread_assignment_transitioned"})

WEBHOOK_EVENT_TYPES = sorted(
    THREAD_UPSERT_EVENTS
    | THREAD_MESSAGE_EVENTS
    | CUSTOMER_EVENTS
    | DISCUSSION_EVENTS
    | DISCUSSION_MESSAGE_EVENTS
    | COMPANY_EVENTS
    | TENANT_EVENTS
    | USER_EVENTS
    | MACHINE_USER_EVENTS
)
