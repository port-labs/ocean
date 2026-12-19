from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from main import on_resync_accounts
from plain.client import PlainClient
from plain.exceptions import PlainEntityNotFoundError
from plain.queries import GET_ACCOUNT, LIST_ACCOUNTS
from tests.kind_helpers import (
    collect_pages,
    exporter_kinds,
    make_client,
    node_selection,
)

RAW_ACCOUNT = {
    "id": "te_1",
    "name": "Acme",
    "source": "HUBSPOT",
    "accountFields": [
        {
            "id": "tef_1",
            "source": "hubspot",
            "externalFieldId": "lifecyclestage",
            "value": {
                "__typename": "AccountFieldStringValue",
                "stringValue": "Customer",
            },
        },
        {
            "id": "tef_2",
            "source": "hubspot",
            "externalFieldId": "hs_object_id",
            "value": {"__typename": "AccountFieldNumberValue", "numberValue": 7},
        },
    ],
}


def test_list_accounts_query_contains_account_fields() -> None:
    selection = node_selection(LIST_ACCOUNTS)

    for name in (
        "id",
        "externalId",
        "name",
        "url",
        "source",
        "primaryDomain",
        "alternateDomains",
        "isDomainAutoJoinEnabled",
        "tier",
        "accountFields",
        "externalFieldId",
        "createdAt",
        "updatedAt",
    ):
        assert name in selection
    assert "hasNextPage" in LIST_ACCOUNTS
    assert "endCursor" in LIST_ACCOUNTS
    assert "$filters: AccountsFilter" in LIST_ACCOUNTS


def test_account_query_reads_every_field_value_type() -> None:
    for fragment in (
        "AccountFieldStringValue",
        "AccountFieldNumberValue",
        "AccountFieldBooleanValue",
        "AccountFieldStringArrayValue",
        "AccountFieldDateTimeValue",
        "AccountFieldUserReferenceValue",
        "AccountFieldAccountReferenceValue",
    ):
        assert f"... on {fragment}" in LIST_ACCOUNTS
        assert f"... on {fragment}" in GET_ACCOUNT


def test_account_kind_replaces_tenant_in_spec() -> None:
    kinds = exporter_kinds()
    assert "account" in kinds
    assert "tenant" not in kinds


async def _paged(
    client: PlainClient, pages: list[list[dict[str, Any]]]
) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    async def paginate_connection(
        query: str,
        operation_name: str,
        variables: dict[str, Any] | None,
        connection_path: str,
        *,
        after: str | None = None,
    ) -> Any:
        seen.update(
            query=query,
            operation_name=operation_name,
            variables=variables,
            connection_path=connection_path,
        )
        for page in pages:
            yield page

    client.paginate_connection = paginate_connection  # type: ignore[method-assign]
    seen["batches"] = await collect_pages(client.get_accounts())
    return seen


async def test_get_accounts_yields_flattened_pages() -> None:
    seen = await _paged(make_client(), [[RAW_ACCOUNT], [RAW_ACCOUNT]])

    assert seen["query"] is LIST_ACCOUNTS
    assert seen["operation_name"] == "ListAccounts"
    assert seen["connection_path"] == "data.accounts"
    assert len(seen["batches"]) == 2
    account = seen["batches"][0][0]
    assert account["fields"] == {"lifecyclestage": "Customer", "hs_object_id": 7}
    assert "accountFields" not in account


async def test_get_accounts_sends_no_filters_variable_by_default() -> None:
    # Plain rejects ``filters: null``, so with no sources the variable is omitted.
    seen = await _paged(make_client(), [[RAW_ACCOUNT]])
    assert seen["variables"] is None


def _selector(**options: Any) -> MagicMock:
    resource_config = MagicMock()
    resource_config.selector = MagicMock(
        sources=options.get("sources"), field_ids=options.get("field_ids")
    )
    resource_mock = MagicMock()
    resource_mock.resource_config = resource_config
    return resource_mock


async def test_get_accounts_applies_the_source_filter_and_field_ids() -> None:
    selector = _selector(sources=["HUBSPOT"], field_ids=["lifecyclestage"])
    with patch("plain.client.resource", selector):
        seen = await _paged(make_client(), [[RAW_ACCOUNT]])

    assert seen["variables"] == {"filters": {"sources": ["HUBSPOT"]}}
    assert seen["batches"][0][0]["fields"] == {"lifecyclestage": "Customer"}


async def test_get_account_flattens_and_applies_field_ids() -> None:
    client = make_client()
    client.execute = AsyncMock(return_value={"account": RAW_ACCOUNT})  # type: ignore[method-assign]

    everything = await client.get_account("te_1")
    assert everything["fields"] == {"lifecyclestage": "Customer", "hs_object_id": 7}
    limited = await client.get_account("te_1", ["hs_object_id"])
    assert limited["fields"] == {"hs_object_id": 7}

    assert client.execute.await_args_list[0].args[0] is GET_ACCOUNT
    assert client.execute.await_args_list[0].args[1] == {"accountId": "te_1"}


async def test_get_account_raises_not_found_for_a_missing_account() -> None:
    client = make_client()
    client.execute = AsyncMock(return_value={"account": None})  # type: ignore[method-assign]

    with pytest.raises(PlainEntityNotFoundError, match="account 'te_9' was not found"):
        await client.get_account("te_9")


async def test_resync_accounts_yields_batches() -> None:
    expected = [[{"id": "te_1", "name": "Acme"}]]

    class FakeClient:
        def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
            pass

        async def get_accounts(self) -> Any:
            for batch in expected:
                yield batch

    with patch("main.PlainClient", FakeClient):
        assert on_resync_accounts is not None
        batches = await collect_pages(on_resync_accounts("account"))

    assert batches == expected
