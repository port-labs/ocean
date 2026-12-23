import json

import httpx
from port_ocean.exceptions.execution_manager import ActionExecutionError


class MissingExecutionPropertyError(ActionExecutionError):
    """Raised when a required execution property is absent from the action run."""

    DEFAULT_STATUS_LABEL = "Invalid inputs"


def _response_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except Exception:
        body = None

    if isinstance(body, dict):
        for key in ("error_description", "message", "error"):
            if (value := body.get(key)) is not None:
                return value if isinstance(value, str) else json.dumps(value)

    text = response.text.strip()
    return text or f"HTTP {response.status_code}"


class GitlabTriggerPipelineError(ActionExecutionError):
    """Raised when the GitLab API returns an error while triggering a pipeline."""

    DEFAULT_STATUS_LABEL = "Trigger failed"

    @classmethod
    def from_response(
        cls, response: httpx.Response, prefix: str
    ) -> "GitlabTriggerPipelineError":
        return cls(f"{prefix}: {_response_detail(response)}")


class GitlabCreateMergeRequestError(ActionExecutionError):
    """Raised when the GitLab API returns an error while creating a merge request."""

    @classmethod
    def from_response(
        cls, response: httpx.Response, prefix: str
    ) -> "GitlabCreateMergeRequestError":
        return cls(f"{prefix}: {_response_detail(response)}")


class GitlabUpdateMergeRequestError(ActionExecutionError):
    """Raised when the GitLab API returns an error while updating a merge request."""

    DEFAULT_STATUS_LABEL = "Update failed"

    @classmethod
    def from_response(
        cls, response: httpx.Response, prefix: str
    ) -> "GitlabUpdateMergeRequestError":
        return cls(f"{prefix}: {_response_detail(response)}")


class GitlabCreateMergeRequestCommentError(ActionExecutionError):
    """Raised when the GitLab API returns an error while creating a merge request note."""

    DEFAULT_STATUS_LABEL = "Comment creation failed"

    @classmethod
    def from_response(
        cls, response: httpx.Response, prefix: str
    ) -> "GitlabCreateMergeRequestCommentError":
        return cls(f"{prefix}: {_response_detail(response)}")


class GitlabSetMergeRequestCommentReactionError(ActionExecutionError):
    """Raised when the GitLab API returns an error while updating a note reaction."""

    DEFAULT_STATUS_LABEL = "Reaction update failed"

    @classmethod
    def from_response(
        cls, response: httpx.Response, prefix: str
    ) -> "GitlabSetMergeRequestCommentReactionError":
        return cls(f"{prefix}: {_response_detail(response)}")


class MergeRequestReviewNoteTimestampError(Exception):
    """Raised when a review-state note has no ``created_at`` with a UTC offset.

    Such a note can't be ordered or compared with the head push, and dropping it
    could turn a pending request for changes into ``approved`` or ``none``.
    """

    def __init__(self, note_id: int) -> None:
        super().__init__(
            f"Review note {note_id} has no created_at with a UTC offset; "
            "cannot place it relative to the head push"
        )
        self.note_id = note_id
