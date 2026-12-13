from typing import Annotated, TypeVar

from pydantic import AfterValidator

T = TypeVar("T")


def _dedupe(values: list[T]) -> list[T]:
    return list(dict.fromkeys(values))


UniqueList = Annotated[list[T], AfterValidator(_dedupe)]
"""A list with duplicates removed, order preserved."""
