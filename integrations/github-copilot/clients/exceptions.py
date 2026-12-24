class ResourceUnavailableError(Exception):
    """A request got a 404, or a status code the caller ignores, so the resource couldn't be read."""


class OrganizationNotFoundError(Exception):
    """The configured ``githubOrganization`` doesn't exist, or the token can't see it."""


class AgentTasksAccessError(Exception):
    """
    The Agent Tasks API couldn't be read at all. Raised instead of returning
    nothing, so the resync fails and Ocean keeps the entities already synced.
    """
