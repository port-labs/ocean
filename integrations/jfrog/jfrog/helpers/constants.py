# Build runs of repositories outside any project live in this build-info repo.
DEFAULT_BUILD_INFO_REPO = "artifactory-build-info"
# AQL finds the files of a remote repository under `<key>-cache`.
REMOTE_CACHE_SUFFIX = "-cache"

# The only path JFrog webhook subscriptions deliver to.
WEBHOOK_PATH = "/webhook"

DEFAULT_TIMEOUT = 60
AQL_TIMEOUT = 120
# Artifactory rejects AQL text of 6,000 characters or more.
AQL_MAX_LENGTH = 6000
AQL_PAGE_SIZE = 1000
# Xray list endpoints take `num_of_rows`; 1,000 keeps responses small.
XRAY_PAGE_SIZE = 1000
MAX_CONCURRENT_REQUESTS = 10

ACCESS_TOKENS_DOCS_URL = (
    "https://jfrog.com/help/r/jfrog-platform-administration-documentation/access-tokens"
)

# Endpoint prefix -> the permission a 403 on it means is missing.
REQUIRED_PERMISSIONS: dict[str, str] = {
    "access/api/v1/projects": "platform admin, or Project Admin of the project",
    "artifactory/api/storageinfo": "admin",
    "artifactory/api/search/aql": "Read on the repositories being synced",
    "artifactory/api/build": "Read on the build-info repository",
    "artifactory/api/repositories": "Read on the repository",
    "xray/": "Read on the repositories, with Xray indexing them",
    "event/api": "admin or the Manage Webhooks role",
}
