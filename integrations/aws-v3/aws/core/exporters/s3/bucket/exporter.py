from typing import Any
from collections.abc import AsyncGenerator

from aws.core.client.proxy import AioBaseClientProxy
from aws.core.exporters.s3.bucket.actions import S3BucketActionsMap
from aws.core.exporters.s3.bucket.models import Bucket
from aws.core.exporters.s3.bucket.models import (
    SingleBucketRequest,
    PaginatedBucketRequest,
)
from aws.core.helpers.types import SupportedServices
from aws.core.interfaces.exporter import IResourceExporter
from aws.core.modeling.resource_inspector import ResourceInspector


class S3BucketExporter(IResourceExporter[list[dict[str, Any]]]):
    _service_name: SupportedServices = "s3"
    _model_cls: type[Bucket] = Bucket
    _actions_map: type[S3BucketActionsMap] = S3BucketActionsMap

    async def get_resource(self, options: SingleBucketRequest) -> dict[str, Any]:
        """Fetch detailed attributes of a single S3 bucket."""

        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            # Live-event single-bucket fetch only has a bucket name from CloudTrail.
            # The inspector would still build a stub resource from that name even if
            # the bucket is gone. Confirm it exists so a missing bucket raises and
            # the live-event handler can treat the update as a delete instead.
            await proxy.client.head_bucket(Bucket=options.bucket_name)  # type: ignore[attr-defined]

            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            response = await inspector.inspect(
                [{"Name": options.bucket_name}],
                options.include,
                extra_context={"AccountId": options.account_id},
            )

            return response[0]

    async def get_paginated_resources(
        self, options: PaginatedBucketRequest
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """Yield pages of S3 bucket information, fetched using pagination."""

        async with AioBaseClientProxy(
            self.session, options.region, self._service_name
        ) as proxy:
            inspector = ResourceInspector(
                proxy.client, self._actions_map(), lambda: self._model_cls()
            )
            paginator = proxy.get_paginator("list_buckets", "Buckets")
            # AWS only honors BucketRegion on that region's own endpoint, which
            # the proxy above already targets.
            paginate_kwargs: dict[str, Any] = (
                {"BucketRegion": options.region} if options.scope_to_region else {}
            )

            async for buckets in paginator.paginate(**paginate_kwargs):
                action_result = await inspector.inspect(
                    buckets,
                    options.include,
                    extra_context={
                        "AccountId": options.account_id,
                    },
                )
                yield action_result
