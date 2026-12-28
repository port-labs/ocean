from unittest.mock import MagicMock, patch

from notion.core import resync
from notion.core.resync import resync_kind
from tests.helpers import FakeNotion, as_client, collect
from tests.payloads import user


async def test_streams_the_kinds_batches() -> None:
    fake = FakeNotion(paginated={"users": [[user()], [user("u2")]]})
    with patch.object(resync, "create_notion_client", return_value=as_client(fake)):
        batches = await collect(resync_kind("user", MagicMock()))
    assert batches == [[user()], [user("u2")]]


async def test_unknown_kind_yields_nothing_and_does_not_raise() -> None:
    with patch.object(resync, "create_notion_client") as factory:
        assert await collect(resync_kind("not-a-kind", MagicMock())) == []
    factory.assert_not_called()
