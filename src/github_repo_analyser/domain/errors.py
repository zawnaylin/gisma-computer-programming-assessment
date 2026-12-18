class RepositoryNotFound(Exception):
    """The repository does not exist or is not visible to the current credentials."""


class RemoteServiceError(Exception):
    """The remote service could not be reached or returned an unexpected response."""
