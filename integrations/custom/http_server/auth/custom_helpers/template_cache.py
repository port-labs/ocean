"""Manages caching of evaluated templates to avoid re-evaluation on every request."""

from typing import Any


class TemplateCache:
    """Manages caching of evaluated templates to avoid re-evaluation on every request."""

    def __init__(self) -> None:
        self._auth_response_hash: str | None = None
        self._evaluated_headers: dict[str, str] | None = None
        self._evaluated_query_params: dict[str, Any] | None = None
        self._evaluated_body: dict[str, Any] | None = None

    def invalidate(self) -> None:
        """Invalidate the cache when auth_response changes."""
        self._auth_response_hash = None
        self._evaluated_headers = None
        self._evaluated_query_params = None
        self._evaluated_body = None

    def is_valid(self, current_hash: str | None) -> bool:
        """Check if cache is valid for the given hash."""
        return (
            current_hash is not None
            and self._auth_response_hash == current_hash
            and self._evaluated_headers is not None
            and self._evaluated_query_params is not None
            and self._evaluated_body is not None
        )

    def get_cached(self) -> tuple[dict[str, str], dict[str, Any], dict[str, Any]]:
        """Get cached evaluated templates."""
        return (
            self._evaluated_headers or {},
            self._evaluated_query_params or {},
            self._evaluated_body or {},
        )

    def update(
        self,
        hash_value: str,
        headers: dict[str, str],
        query_params: dict[str, Any],
        body: dict[str, Any],
    ) -> None:
        """Update cache with new evaluated templates."""
        self._auth_response_hash = hash_value
        self._evaluated_headers = headers
        self._evaluated_query_params = query_params
        self._evaluated_body = body
