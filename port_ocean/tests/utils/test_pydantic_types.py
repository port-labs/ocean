from pydantic import BaseModel

from port_ocean.utils.pydantic_types import UniqueList


def test_unique_list_removes_duplicates_and_preserves_order() -> None:
    class Model(BaseModel):
        urls: UniqueList[str]
        types: UniqueList[int] = []

    model = Model(urls=["b", "a", "b", "a", "c"], types=[9, 0, 9])

    assert model.urls == ["b", "a", "c"]
    assert model.types == [9, 0]
    assert Model(urls=[]).types == []
