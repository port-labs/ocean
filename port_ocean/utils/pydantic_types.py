from typing import Annotated, TypeVar

from pydantic import AfterValidator

_UniqueT = TypeVar("_UniqueT")


def _dedupe(values: list[_UniqueT]) -> list[_UniqueT]:
    return list(dict.fromkeys(values))


UniqueList = Annotated[list[_UniqueT], AfterValidator(_dedupe)]
"""A pydantic list field with duplicates removed, order preserved. Items must be hashable."""
