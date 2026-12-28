from notion.core.exporters.user import ListUserOptions, SingleUserOptions, UserExporter
from tests.helpers import FakeNotion, as_client, collect
from tests.payloads import USER_ID, user


async def test_lists_users_with_the_user_capability() -> None:
    fake = FakeNotion(paginated={"users": [[user()]]})
    batches = await collect(
        UserExporter(as_client(fake)).get_resources(ListUserOptions())
    )
    assert batches == [[user()]]
    assert fake.calls == [("users", {"capability": "Read user information"})]


async def test_gets_one_user() -> None:
    fake = FakeNotion(single={f"users/{USER_ID}": user()})
    exporter = UserExporter(as_client(fake))
    assert await exporter.get_resource(SingleUserOptions(user_id=USER_ID)) == user()
