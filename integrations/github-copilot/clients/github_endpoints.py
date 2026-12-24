from enum import Enum


class GithubEndpoints(Enum):
    # Organization endpoints
    COPILOT_ORGANIZATION_METRICS_28_DAY = (
        "orgs/{org}/copilot/metrics/reports/organization-28-day/latest"
    )
    COPILOT_USERS_USAGE_METRICS_28_DAY = (
        "orgs/{org}/copilot/metrics/reports/users-28-day/latest"
    )
    LIST_ACCESSIBLE_ORGS = "user/orgs"
    GET_ORGANIZATION = "orgs/{org}"
    LIST_ORGANIZATION_REPOSITORIES = "orgs/{org}/repos"
    GET_USER_BY_ID = "user/{user_id}"
    GET_REPOSITORY = "repos/{owner}/{repo}"
    LIST_PULL_REQUESTS = "repos/{owner}/{repo}/pulls"

    # Agent Tasks API (public preview). Has its own rate limit budget
    # ("mission_control", 60 requests per 60 seconds).
    LIST_REPOSITORY_AGENT_TASKS = "agents/repos/{owner}/{repo}/tasks"
    GET_REPOSITORY_AGENT_TASK = "agents/repos/{owner}/{repo}/tasks/{task_id}"

    # Enterprise endpoints
    COPILOT_ENTERPRISE_METRICS_28_DAY = (
        "/enterprises/{enterprise}/copilot/metrics/reports/enterprise-28-day/latest"
    )
    COPILOT_ENTERPRISE_USERS_USAGE_METRICS_28_DAY = (
        "/enterprises/{enterprise}/copilot/metrics/reports/users-28-day/latest"
    )
