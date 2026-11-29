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
from gcp_core.search.resource_searches import search_all_projects


async def as_single_page(
    projects: list[dict[str, Any]],
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Yields an already-known project list as one page.

    The project kind's entities *are* the project objects, so a narrowed run has
    nothing left to fetch and only needs them in the generator shape the dispatch
    returns.
    """
    yield projects


async def iterate_per_project(
    project_dependent_callable: Any,
    projects: list[dict[str, Any]],
    *args: Any,
    max_concurrent_projects: int = MAXIMUM_CONCURRENT_REQUESTS,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Runs `project_dependent_callable` once per project, a bounded number at a time.

    A failing project doesn't stop the others: errors are deferred and raised together
    as one flat `ExceptionGroup` after every project has finished. Flat matters, because
    callers filter it by exception type.
    """
    asset_type = kwargs.get("asset_type", "unknown")
    context = f"iterate_per_project[{asset_type}]"

    if not projects:
        logger.debug(f"No project to search for {asset_type}, skipping the fan-out")
        return

    semaphore = BoundedSemaphore(max_concurrent_projects)
    errors: list[Exception] = []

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
    except ExceptionGroup as project_errors:  # noqa: F821
        errors.extend(project_errors.exceptions)

    if errors:
        raise ExceptionGroup(  # noqa: F821
            f"{context} failed with {len(errors)} error(s)", errors
        )


async def iterate_per_available_project(
    project_dependent_callable: Any,
    *args: Any,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Discovers every available project and fans out across each page of them.

    Errors are deferred across pages as well as within one, so a failing project in
    the first page does not stop the last.
    """
    asset_type = kwargs.get("asset_type", "unknown")
    errors: list[Exception] = []

    async for project_page in search_all_projects():
        if not project_page:
            logger.warning(
                f"Searched a page of projects and found none accessible for {asset_type}. "
                "This may be due to unset permissions or no currently existing projects."
            )
            continue
        try:
            async for batch in iterate_per_project(
                project_dependent_callable, project_page, *args, **kwargs
            ):
                yield batch
        except ExceptionGroup as page_errors:  # noqa: F821
            errors.extend(page_errors.exceptions)

    if errors:
        raise ExceptionGroup(  # noqa: F821
            f"iterate_per_available_project[{asset_type}] failed with "
            f"{len(errors)} error(s)",
            errors,
        )


def resolve_project_iterator(
    project_dependent_callable: Any,
    *args: Any,
    projects: list[dict[str, Any]] | None = None,
    **kwargs: Any,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Picks the iterator for the run, so no caller has to repeat the choice.

    `None` is a full resync and the projects are discovered. A list is an incremental
    run that already knows which projects changed, so it goes straight to the fan-out,
    and an empty list means nothing changed and nothing is fetched.
    """
    if projects is None:
        return iterate_per_available_project(
            project_dependent_callable, *args, **kwargs
        )
    return iterate_per_project(project_dependent_callable, projects, *args, **kwargs)
