WEBHOOK_PATH_SUFFIX = "/integration/webhook"
WEBHOOK_NAME = "Port-Ocean-Events-Webhook"
WEBHOOK_TARGET_VERSION = "2026-10-26"
SIGNATURE_HEADER = "plain-request-signature"
TIMELINE_NESTED_PAGE_SIZE = 50
SLACK_DISCUSSION_CHANNEL_TYPE = "ThreadDiscussionSlackChannelDetails"
OPEN_DISCUSSION_STATUS = "OPEN"
# Redis pool for Plain's GraphQL API quota (one quota per workspace, shared by
# every API key).
RATE_LIMIT_POOL = "graphql"
# Longest a live event waits before retrying after a 429 (one rate-limit window).
MAX_LIVE_EVENT_RETRY_DELAY_SECONDS = 60.0
# Plain rejects rate-limited requests before running them (standard gateway
# rate limiting), so a mutation that gets a 429 is resent after waiting, up to
# this many times. Other failures are never resent: the mutation
# may have run.
MUTATION_RATE_LIMIT_MAX_RETRIES = 3
# Longest single wait before resending a mutation (one rate-limit window).
MAX_MUTATION_RETRY_WAIT_SECONDS = 60.0
# Wait before resending when Plain gave neither retry-after nor usable quota
# headers; doubled on every retry.
MUTATION_RETRY_FALLBACK_WAIT_SECONDS = 2.0

# Canonical event types from Plain webhook schema 2026-10-26.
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

ACCOUNT_DELETE_EVENTS = frozenset({"account.account_deleted"})
ACCOUNT_UPSERT_EVENTS = frozenset(
    {
        "account.account_created",
        "account.account_updated",
        "account.account_field_created",
        "account.account_field_updated",
        "account.account_field_deleted",
    }
)
ACCOUNT_EVENTS = ACCOUNT_UPSERT_EVENTS | ACCOUNT_DELETE_EVENTS
# A customer joining or leaving an account changes the customer's account relation.
CUSTOMER_MEMBERSHIP_EVENTS = frozenset({"account.account_membership_changed"})
USER_EVENTS = frozenset({"thread.thread_assignment_transitioned"})
MACHINE_USER_EVENTS = frozenset({"thread.thread_assignment_transitioned"})

WEBHOOK_EVENT_TYPES = sorted(
    THREAD_UPSERT_EVENTS
    | THREAD_MESSAGE_EVENTS
    | CUSTOMER_EVENTS
    | DISCUSSION_EVENTS
    | DISCUSSION_MESSAGE_EVENTS
    | ACCOUNT_EVENTS
    | CUSTOMER_MEMBERSHIP_EVENTS
    | USER_EVENTS
    | MACHINE_USER_EVENTS
)
