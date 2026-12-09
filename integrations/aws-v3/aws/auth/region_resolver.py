from aiobotocore.session import AioSession
from loguru import logger

from aws.utils import Consts, RegionHelper
from aws_integration.overrides import AWSResourceSelector


class RegionResolver:
    """Handles AWS region discovery and filtering."""

    def __init__(
        self,
        session: AioSession,
        selector: AWSResourceSelector,
        account_id: str | None = None,
    ):
        self.session = session
        self.selector = selector
        self.account_id = account_id

    async def get_enabled_regions(self) -> list[str]:
        if RegionHelper.get_partition() != Consts.default_partition:
            return await RegionHelper.get_all_available_regions(self.session)

        async with self.session.create_client("account", region_name=None) as client:
            response = await client.list_regions(
                RegionOptStatusContains=["ENABLED", "ENABLED_BY_DEFAULT"]
            )
            regions = [region["RegionName"] for region in response.get("Regions", [])]
            logger.debug(f"Retrieved enabled regions: {regions}")
            return regions

    async def get_allowed_regions(self) -> set[str]:
        enabled_regions = await self.get_enabled_regions()
        allowed_regions = {
            region
            for region in enabled_regions
            if self.selector.is_region_allowed(region)
        }
        return allowed_regions
