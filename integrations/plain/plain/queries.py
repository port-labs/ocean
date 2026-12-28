_ACCOUNT_FIELDS = """
id
externalId
name
url
source
primaryDomain
alternateDomains
isDomainAutoJoinEnabled
tier {
  id
  name
  externalId
  color
  isDefault
  defaultThreadPriority
}
accountFields {
  id
  source
  externalFieldId
  value {
    __typename
    ... on AccountFieldStringValue {
      stringValue
    }
    ... on AccountFieldNumberValue {
      numberValue
    }
    ... on AccountFieldBooleanValue {
      booleanValue
    }
    ... on AccountFieldStringArrayValue {
      arrayValue
    }
    ... on AccountFieldDateTimeValue {
      dateValue {
        iso8601
      }
    }
    ... on AccountFieldUserReferenceValue {
      userReferenceValues
    }
    ... on AccountFieldAccountReferenceValue {
      accountReferenceValues
    }
  }
}
createdAt {
  iso8601
}
updatedAt {
  iso8601
}
""".strip()

_USER_FIELDS = """
id
fullName
publicName
email
status
role {
  id
  name
  key
}
""".strip()

_MACHINE_USER_FIELDS = """
id
fullName
publicName
description
type
isCustomAgent
isAssignableToThreads
isDeleted
createdAt {
  iso8601
}
updatedAt {
  iso8601
}
""".strip()


def _indent(selection: str, spaces: int) -> str:
    prefix = " " * spaces
    return "\n".join(prefix + line for line in selection.splitlines())


LIST_ACCOUNTS = f"""
query ListAccounts($first: Int, $after: String, $filters: AccountsFilter) {{
  accounts(first: $first, after: $after, filters: $filters) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
{_indent(_ACCOUNT_FIELDS, 8)}
      }}
    }}
  }}
}}
""".strip()

GET_ACCOUNT = f"""
query GetAccount($accountId: ID!) {{
  account(accountId: $accountId) {{
{_indent(_ACCOUNT_FIELDS, 4)}
  }}
}}
""".strip()

LIST_USERS = f"""
query ListUsers($first: Int, $after: String) {{
  users(first: $first, after: $after) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
{_indent(_USER_FIELDS, 8)}
      }}
    }}
  }}
}}
""".strip()

GET_USER = f"""
query GetUser($userId: ID!) {{
  user(userId: $userId) {{
{_indent(_USER_FIELDS, 4)}
  }}
}}
""".strip()

LIST_MACHINE_USERS = f"""
query ListMachineUsers($first: Int, $after: String) {{
  machineUsers(first: $first, after: $after) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
{_indent(_MACHINE_USER_FIELDS, 8)}
      }}
    }}
  }}
}}
""".strip()

GET_MACHINE_USER = f"""
query GetMachineUser($machineUserId: ID!) {{
  machineUser(machineUserId: $machineUserId) {{
{_indent(_MACHINE_USER_FIELDS, 4)}
  }}
}}
""".strip()

_CUSTOMER_FIELDS = """
id
externalId
fullName
shortName
email {
  email
}
accountMemberships(first: 100) {
  edges {
    node {
      account {
        id
      }
    }
  }
}
createdAt {
  iso8601
}
updatedAt {
  iso8601
}
""".strip()

_THREAD_FIELDS = """
id
ref
url
externalId
title
description
status
statusChangedAt {
  iso8601
}
statusDetail {
  __typename
}
firstOutboundMessageInfo {
  timestamp {
    iso8601
  }
}
priority
customer {
  id
}
account {
  id
}
tier {
  id
  name
}
assignedTo {
  __typename
  ... on User {
    id
  }
  ... on MachineUser {
    id
  }
  ... on System {
    id
  }
}
labels {
  id
  labelType {
    id
    name
  }
}
threadFields {
  id
  key
  type
  stringValue
  booleanValue
  numberValue
  dateValue {
    iso8601
  }
}
createdAt {
  iso8601
}
updatedAt {
  iso8601
}
""".strip()

THREAD_LINKS_PAGE_SIZE = 25

# Optional selection, appended to the thread fields only when the thread selector
# sets includeLinks. Needs the threadLink:read permission.
_THREAD_LINKS_FIELDS = f"""
links(first: {THREAD_LINKS_PAGE_SIZE}) {{
  pageInfo {{
    hasNextPage
  }}
  edges {{
    node {{
      id
      sourceType
      sourceId
      title
      url
      status
      linkType
    }}
  }}
}}
""".strip()


LIST_CUSTOMERS = f"""
query ListCustomers($first: Int, $after: String) {{
  customers(first: $first, after: $after) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
{_indent(_CUSTOMER_FIELDS, 8)}
      }}
    }}
  }}
}}
""".strip()

GET_CUSTOMER = f"""
query GetCustomer($customerId: ID!) {{
  customer(customerId: $customerId) {{
{_indent(_CUSTOMER_FIELDS, 4)}
  }}
}}
""".strip()


def _list_threads_query(fields: str) -> str:
    return f"""
query ListThreads($first: Int, $after: String, $filters: ThreadsFilter) {{
  threads(first: $first, after: $after, filters: $filters) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
{_indent(fields, 8)}
      }}
    }}
  }}
}}
""".strip()


def _get_thread_query(fields: str) -> str:
    return f"""
query GetThread($threadId: ID!) {{
  thread(threadId: $threadId) {{
{_indent(fields, 4)}
  }}
}}
""".strip()


LIST_THREADS = _list_threads_query(_THREAD_FIELDS)
GET_THREAD = _get_thread_query(_THREAD_FIELDS)
LIST_THREADS_WITH_LINKS = _list_threads_query(
    f"{_THREAD_FIELDS}\n{_THREAD_LINKS_FIELDS}"
)
GET_THREAD_WITH_LINKS = _get_thread_query(f"{_THREAD_FIELDS}\n{_THREAD_LINKS_FIELDS}")

LIST_THREAD_IDS = """
query ListThreadIds($first: Int, $after: String, $filters: ThreadsFilter) {
  threads(first: $first, after: $after, filters: $filters) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
      }
    }
  }
}
""".strip()

_TIMELINE_ENTRY_FIELDS = """
id
threadId
timestamp {
  iso8601
}
llmText
actor {
  __typename
  ... on UserActor {
    user {
      id
    }
  }
  ... on CustomerActor {
    customer {
      id
    }
  }
  ... on MachineUserActor {
    machineUser {
      id
    }
  }
}
entry {
  __typename
}
""".strip()

_DISCUSSION_FIELDS = """
id
threadId
title
status
agentStatus
visibility
isUnread
createdAt {
  iso8601
}
updatedAt {
  iso8601
}
lastActivityAt {
  iso8601
}
resolvedAt {
  iso8601
}
channelDetails {
  __typename
  ... on ThreadDiscussionSlackChannelDetails {
    slackChannelName
    slackMessageLink
  }
  ... on ThreadDiscussionEmailChannelDetails {
    emailRecipients
  }
}
createdBy {
  __typename
  ... on UserActor {
    userId
  }
  ... on CustomerActor {
    customerId
  }
  ... on MachineUserActor {
    machineUserId
  }
  ... on SystemActor {
    systemId
  }
}
""".strip()

LIST_THREAD_TIMELINES = f"""
query ListThreadTimelines($first: Int, $after: String, $filters: ThreadsFilter, $timelineFirst: Int) {{
  threads(first: $first, after: $after, filters: $filters) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
        id
        timelineEntries(first: $timelineFirst) {{
          pageInfo {{
            hasNextPage
            endCursor
          }}
          edges {{
            node {{
{_indent(_TIMELINE_ENTRY_FIELDS, 14)}
            }}
          }}
        }}
      }}
    }}
  }}
}}
""".strip()

THREAD_TIMELINE = f"""
query ThreadTimeline($threadId: ID!, $first: Int, $after: String) {{
  thread(threadId: $threadId) {{
    timelineEntries(first: $first, after: $after) {{
      pageInfo {{
        hasNextPage
        endCursor
      }}
      edges {{
        node {{
{_indent(_TIMELINE_ENTRY_FIELDS, 10)}
        }}
      }}
    }}
  }}
}}
""".strip()

GET_TIMELINE_ENTRY = f"""
query GetTimelineEntry($customerId: ID!, $timelineEntryId: ID!) {{
  timelineEntry(customerId: $customerId, timelineEntryId: $timelineEntryId) {{
{_indent(_TIMELINE_ENTRY_FIELDS, 4)}
  }}
}}
""".strip()

THREAD_DISCUSSIONS = f"""
query ThreadDiscussions($threadIds: [ID!]!, $first: Int, $after: String) {{
  discussions(
    first: $first
    after: $after
    filters: {{ threadIds: $threadIds }}
    sortBy: {{ field: CREATED_AT, direction: ASC }}
  ) {{
    pageInfo {{
      hasNextPage
      endCursor
    }}
    edges {{
      node {{
{_indent(_DISCUSSION_FIELDS, 8)}
      }}
    }}
  }}
}}
""".strip()

GET_DISCUSSION = f"""
query GetDiscussion($discussionId: ID!) {{
  discussion(discussionId: $discussionId) {{
{_indent(_DISCUSSION_FIELDS, 4)}
  }}
}}
""".strip()

THREAD_DISCUSSION_IDS = """
query ThreadDiscussionIds($threadIds: [ID!]!, $first: Int, $after: String) {
  discussions(
    first: $first
    after: $after
    filters: { threadIds: $threadIds }
    sortBy: { field: CREATED_AT, direction: ASC }
  ) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        threadId
        channelDetails {
          __typename
        }
      }
    }
  }
}
""".strip()

THREAD_DISCUSSION_STATUSES = """
query ThreadDiscussionStatuses($threadIds: [ID!]!, $first: Int, $after: String) {
  discussions(
    first: $first
    after: $after
    filters: { threadIds: $threadIds }
    sortBy: { field: CREATED_AT, direction: ASC }
  ) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        threadId
        status
        channelDetails {
          __typename
        }
      }
    }
  }
}
""".strip()

DISCUSSION_MESSAGES = """
query DiscussionMessages($discussionId: ID!, $first: Int, $after: String) {
  discussion(discussionId: $discussionId) {
    threadId
    messages(first: $first, after: $after) {
      pageInfo {
        hasNextPage
        endCursor
      }
      edges {
        node {
          id
          threadDiscussionId
          type
          text
          slackMessageLink
          createdAt {
            iso8601
          }
          createdBy {
            __typename
            ... on UserActor {
              userId
            }
            ... on CustomerActor {
              customerId
            }
            ... on MachineUserActor {
              machineUserId
            }
            ... on SystemActor {
              systemId
            }
          }
        }
      }
    }
  }
}
""".strip()

LIST_WEBHOOK_TARGETS = """
query ListWebhookTargets($first: Int, $after: String) {
  webhookTargets(first: $first, after: $after) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        url
        description
        isEnabled
        version
        eventSubscriptions {
          eventType
        }
      }
    }
  }
}
""".strip()

CREATE_WEBHOOK_TARGET = """
mutation CreateWebhookTarget($input: CreateWebhookTargetInput!) {
  createWebhookTarget(input: $input) {
    webhookTarget {
      id
      url
      description
      isEnabled
      version
    }
    error {
      message
      type
      code
    }
  }
}
""".strip()

UPDATE_WEBHOOK_TARGET = """
mutation UpdateWebhookTarget($input: UpdateWebhookTargetInput!) {
  updateWebhookTarget(input: $input) {
    webhookTarget {
      id
      url
      description
      isEnabled
      version
    }
    error {
      message
      type
      code
    }
  }
}
""".strip()

MY_WORKSPACE = """
query MyWorkspace {
  myWorkspace {
    id
    name
  }
}
""".strip()

MY_PERMISSIONS = """
query MyPermissions {
  myPermissions {
    permissions
  }
}
""".strip()

# --- Action mutations -------------------------------------------------------

_MUTATION_ERROR = """
error {
      message
      type
      code
      fields {
        field
        message
      }
      permissionDenials {
        permission
        resource
      }
    }
""".strip()

_THREAD_SUMMARY = "thread { id ref title status priority }"

CREATE_THREAD_MUTATION = f"""
mutation CreateThread($input: CreateThreadInput!) {{
  createThread(input: $input) {{
    {_THREAD_SUMMARY}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

REPLY_TO_THREAD_MUTATION = f"""
mutation ReplyToThread($input: ReplyToThreadInput!) {{
  replyToThread(input: $input) {{
    {_MUTATION_ERROR}
  }}
}}
""".strip()

CREATE_NOTE_MUTATION = f"""
mutation CreateNote($input: CreateNoteInput!) {{
  createNote(input: $input) {{
    note {{
      id
    }}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

MARK_THREAD_AS_DONE_MUTATION = f"""
mutation MarkThreadAsDone($input: MarkThreadAsDoneInput!) {{
  markThreadAsDone(input: $input) {{
    {_THREAD_SUMMARY}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

MARK_THREAD_AS_TODO_MUTATION = f"""
mutation MarkThreadAsTodo($input: MarkThreadAsTodoInput!) {{
  markThreadAsTodo(input: $input) {{
    {_THREAD_SUMMARY}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

ASSIGN_THREAD_MUTATION = f"""
mutation AssignThread($input: AssignThreadInput!) {{
  assignThread(input: $input) {{
    {_THREAD_SUMMARY}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

CREATE_THREAD_LINK_MUTATION = f"""
mutation CreateThreadLink($input: CreateThreadLinkInput!) {{
  createThreadLink(input: $input) {{
    threadLink {{
      id
      threadId
      sourceType
      sourceId
      title
      url
      status
      linkType
    }}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

UNASSIGN_THREAD_MUTATION = f"""
mutation UnassignThread($input: UnassignThreadInput!) {{
  unassignThread(input: $input) {{
    {_THREAD_SUMMARY}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

CHANGE_THREAD_PRIORITY_MUTATION = f"""
mutation ChangeThreadPriority($input: ChangeThreadPriorityInput!) {{
  changeThreadPriority(input: $input) {{
    {_THREAD_SUMMARY}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

ADD_LABELS_MUTATION = f"""
mutation AddLabels($input: AddLabelsInput!) {{
  addLabels(input: $input) {{
    labels {{
      id
    }}
    {_THREAD_SUMMARY}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

BULK_UPSERT_THREAD_FIELDS_MUTATION = f"""
mutation BulkUpsertThreadFields($input: BulkUpsertThreadFieldsInput!) {{
  bulkUpsertThreadFields(input: $input) {{
    results {{
      result
      threadField {{
        key
        type
      }}
    }}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

SEND_DISCUSSION_MESSAGE_MUTATION = f"""
mutation SendDiscussionMessage($input: SendDiscussionMessageInput!) {{
  sendDiscussionMessage(input: $input) {{
    discussionMessage {{
      id
      threadDiscussionId
    }}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

MARK_CUSTOMER_AS_SPAM_MUTATION = f"""
mutation MarkCustomerAsSpam($input: MarkCustomerAsSpamInput!) {{
  markCustomerAsSpam(input: $input) {{
    customer {{
      id
    }}
    {_MUTATION_ERROR}
  }}
}}
""".strip()

LIST_THREAD_FIELD_SCHEMAS = """
query ListThreadFieldSchemas($first: Int, $after: String) {
  threadFieldSchemas(first: $first, after: $after) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        key
        type
        enumValues
      }
    }
  }
}
""".strip()

GET_THREAD_CUSTOMER_ID = """
query GetThreadCustomerId($threadId: ID!) {
  thread(threadId: $threadId) {
    id
    customer {
      id
    }
  }
}
""".strip()
