from gitlab.clients.gitlab_client import GitLabClient
from settings import settings

_gitlab_client: GitLabClient | None = None


def create_gitlab_client() -> GitLabClient:
    global _gitlab_client
    if _gitlab_client is not None:
        return _gitlab_client

    config = settings()
    _gitlab_client = GitLabClient(config.gitlab_host, config.gitlab_token)
    return _gitlab_client
