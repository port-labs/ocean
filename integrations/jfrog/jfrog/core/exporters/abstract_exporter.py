from abc import ABC, abstractmethod
from typing import Any

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from jfrog.clients.client import JFrogClient


class AbstractJFrogExporter[T: JFrogClient](ABC):
    def __init__(self, client: T) -> None:
        self.client = client

    @abstractmethod
    def get_paginated_resources[
        Options: Any
    ](self, options: Options) -> ASYNC_GENERATOR_RESYNC_TYPE: ...
