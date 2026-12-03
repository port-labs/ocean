from asyncio import BoundedSemaphore
from functools import partial
from typing import Any

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.utils.async_iterators import (
    semaphore_async_iterator,
    stream_independent_async_iterators,
)

from gcp_core.helpers.ratelimiter.base import MAXIMUM_CONCURRENT_REQUESTS


async def iterate_per_project(
    project_dependent_callable: Any,
    project_pages: ASYNC_GENERATOR_RESYNC_TYPE,
    *args: Any,
    max_concurrent_projects: int = MAXIMUM_CONCURRENT_REQUESTS,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Fans out `project_dependent_callable` across the projects of every given page.

    `project_pages` is the run's scope, `gcp_core.audit_log.get_projects_in_scope`: the
    whole listing on a full resync, only the changed projects on an incremental run.
    Taking it as an argument is what keeps the choice out of here and out of every
    caller - this fans out over whatever it is handed, and an empty scope fetches
    nothing.

    A failing project doesn't stop the others: errors are deferred across pages as well
    as within one, and raised together as one flat `ExceptionGroup` once every project
    has finished. Flat matters, because callers filter it by exception type.
    """
    asset_type = kwargs.get("asset_type", "unknown")
    context = f"iterate_per_project[{asset_type}]"
    semaphore = BoundedSemaphore(max_concurrent_projects)
    errors: list[Exception] = []

    async for projects in project_pages:
        if not projects:
            logger.debug(f"No project to search for {asset_type}, skipping the fan-out")
            continue
        try:
            async for batch in stream_independent_async_iterators(
                *[
                    semaphore_async_iterator(
                        semaphore,
                        partial(project_dependent_callable, project, *args, **kwargs),
                    )
                    for project in projects
                ],
                context=context,
            ):
                yield batch
        except ExceptionGroup as page_errors:  # noqa: F821
            errors.extend(page_errors.exceptions)

    if errors:
        raise ExceptionGroup(  # noqa: F821
            f"{context} failed with {len(errors)} error(s)", errors
        )
