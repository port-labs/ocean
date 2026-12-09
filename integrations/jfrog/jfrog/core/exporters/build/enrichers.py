from typing import Any
from urllib.parse import quote

from loguru import logger
from port_ocean.core.ocean_types import RAW_ITEM
from port_ocean.utils.queue_utils import process_in_queue

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.core.exporters.abstract_enricher import AbstractEnricher
from jfrog.helpers.constants import MAX_CONCURRENT_REQUESTS
from jfrog.helpers.exceptions import JFrogApiError, JFrogAuthenticationError
from jfrog.helpers.utils import IgnoredError

BUILD_INFO_ENDPOINT = "artifactory/api/build/{name}/{number}"


class VcsEnricher(AbstractEnricher[JFrogClient]):
    """VCS revision, branch and message of each build's latest run, as
    ``__vcs``. They are only in the build-info JSON, so this costs one call
    per build."""

    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]:
        # process_in_queue returns results as they finish, so key them.
        results = dict(
            await process_in_queue(
                list(enumerate(items)),
                self._indexed,
                concurrency=MAX_CONCURRENT_REQUESTS,
            )
        )
        return [results[index] for index in range(len(items))]

    async def _indexed(
        self, indexed: tuple[int, RAW_ITEM]
    ) -> tuple[int, dict[str, Any]]:
        index, build = indexed
        return index, await self._vcs(build)

    async def _vcs(self, build: RAW_ITEM) -> dict[str, Any]:
        params = {"project": build["projectKey"]} if build["projectKey"] else None
        endpoint = BUILD_INFO_ENDPOINT.format(
            name=quote(build["name"], safe=""),
            number=quote(build["latest"]["number"], safe=""),
        )
        try:
            response = await self.client.send_api_request(
                endpoint,
                params=params,
                ignored_errors=[
                    IgnoredError(404, f"Build {build['name']} no longer exists")
                ],
            )
        except JFrogAuthenticationError:
            raise
        except JFrogApiError as error:
            logger.warning(f"Could not read build info for {build['name']}: {error}")
            return {}
        if response is None:
            return {}
        return {"vcs": (response.get("buildInfo") or {}).get("vcs", [])}
