from datetime import datetime


class RepositoryNotFound(Exception):
    """The repository does not exist or is not visible to the current credentials."""


class RemoteServiceError(Exception):
    """The remote service could not be reached or returned an unexpected response."""


class RateLimitExceeded(RemoteServiceError):
    """GitHub's API rate limit is used up. ``retry_at`` is when requests work again, if known."""

    def __init__(self, message: str, retry_at: datetime | None = None) -> None:
        super().__init__(message)
        self.retry_at = retry_at
