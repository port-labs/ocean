from collections.abc import AsyncIterator

from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.memory.models import LiteLLMMemory, MemoryPage
from litellm.core.exporters.memory.options import ListMemoryOptions
from litellm.helpers.exceptions import LitellmResponseError
from litellm.helpers.records import has_identifier
from litellm.helpers.redaction import MEMORY_FIELDS, keep_fields

MEMORY_ENDPOINT = "v1/memory"
# The proxy's maximum page_size for this route (LiteLLM 1.113.1).
MEMORY_PAGE_SIZE = 500


def public_memory(item: RAW_ITEM, include_value: bool) -> RAW_ITEM | None:
    if not has_identifier(item, LiteLLMMemory, MEMORY_ENDPOINT):
        return None
    memory = keep_fields(item, MEMORY_FIELDS)
    if include_value and "value" in item:
        memory["value"] = item["value"]
    return memory


class MemoryExporter(AbstractExporter[ListMemoryOptions]):
    async def get_resources(
        self, options: ListMemoryOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        """Page through memory by page number.

        The proxy orders by updated_at with an offset, so an entry written during
        the sync can shift the pages and hide another entry. If fewer distinct
        entries were read than the proxy reports, the sync fails instead of
        letting Port delete the entry it missed.
        """
        seen: set[str] = set()
        skipped = 0
        page_number = 1
        while True:
            page = await self._read_page(page_number)
            before = len(seen) + skipped
            batch: list[RAW_ITEM] = []
            for item in page.memories:
                memory = public_memory(item, options.include_value)
                if memory is None:
                    skipped += 1
                    continue
                seen.add(str(memory["memory_id"]))
                batch.append(memory)
            if batch:
                yield batch
            if len(page.memories) < MEMORY_PAGE_SIZE:
                break
            if len(seen) + skipped == before:
                raise LitellmResponseError(
                    f"LiteLLM returned page {page_number} of {MEMORY_ENDPOINT} "
                    "with no new entries. Check that the proxy honors the page "
                    "parameter."
                )
            page_number += 1
        if len(seen) + skipped < page.total:
            raise LitellmResponseError(
                f"LiteLLM reported {page.total} memory entries but {len(seen)} were "
                "read, probably because entries changed during the sync. The sync "
                "stopped so the missing entries are not deleted; the next resync "
                "reads them again."
            )

    async def _read_page(self, page_number: int) -> MemoryPage:
        payload = await self.client.send_api_request(
            MEMORY_ENDPOINT,
            params={"page": page_number, "page_size": MEMORY_PAGE_SIZE},
        )
        try:
            return MemoryPage.model_validate(payload)
        except ValidationError as error:
            raise LitellmResponseError(
                f"LiteLLM returned a page from {MEMORY_ENDPOINT} that is not "
                "a memories and total object. Check the proxy version."
            ) from error
