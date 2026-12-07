
JiraDeletedIssueEvent: str = "jira:issue_deleted"
JiraDeletedProjectEvent: str = "project_deleted"
JiraDeletedUserEvent: str = "user_deleted"

JiraIssueEvents: list[str] = [
    "jira:issue_created",
    "jira:issue_updated",
    JiraDeletedIssueEvent,
]

JiraProjectEvents: list[str] = [
    "project_created",
    "project_updated",
    JiraDeletedProjectEvent,
]

JiraUserEvents: list[str] = [
    "user_created",
    "user_updated",
    JiraDeletedUserEvent,
]
