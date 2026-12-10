def normalize_environment_url(environment_url: str) -> str:
    """Canonical Dataverse URL: the key for the client cache and the entity `url`."""
    return environment_url.strip().rstrip("/").lower()
