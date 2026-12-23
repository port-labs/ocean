"""Base classes of the definitions an integration publishes."""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

from port_ocean.core.integrations.base import BaseIntegration


class DefinitionModel(BaseModel):
    """Declares the keys we rely on and keeps every other key as is."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    SHA_EXCLUDED_KEYS: ClassVar[frozenset[str]] = frozenset()

    def to_json_dict(self) -> dict[str, Any]:
        """The published content, under JSON names, without unset or null keys."""
        return self.model_dump(
            mode="json", by_alias=True, exclude_unset=True, exclude_none=True
        )

    def sha(self) -> str:
        """sha256 of the canonical JSON (stable across key order)."""
        content = {
            key: value
            for key, value in self.to_json_dict().items()
            if key not in self.SHA_EXCLUDED_KEYS
        }
        canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


ModelT = TypeVar("ModelT", bound=DefinitionModel)


class IntegrationDefinition(ABC, Generic[ModelT]):
    """One definition. Subclass it, then add the class to the registry."""

    TYPE: ClassVar[str]
    # Name of the exported file, which is also its name in the version folder in S3.
    FILE_NAME: ClassVar[str]

    @classmethod
    @abstractmethod
    def build(
        cls, integration_class: type[BaseIntegration], path: Path
    ) -> ModelT | None:
        """The content, or None when the integration has nothing to publish.

        *path* is the integration directory (the one that holds ``.port/``).
        Must not access the network or write files.
        """
