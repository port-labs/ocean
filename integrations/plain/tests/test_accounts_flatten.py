from plain.accounts import flatten_account


def _field(key: str, typename: str, **value: object) -> dict[str, object]:
    return {
        "id": f"tef_{key}",
        "source": "hubspot",
        "externalFieldId": key,
        "value": {"__typename": typename, **value},
    }


def test_flattens_every_value_type() -> None:
    account = {
        "id": "te_1",
        "accountFields": [
            _field("s", "AccountFieldStringValue", stringValue="x"),
            _field("n", "AccountFieldNumberValue", numberValue=1.5),
            _field("b", "AccountFieldBooleanValue", booleanValue=False),
            _field("a", "AccountFieldStringArrayValue", arrayValue=["p", "q"]),
            _field(
                "d",
                "AccountFieldDateTimeValue",
                dateValue={"iso8601": "2026-01-02T03:04:05.000Z"},
            ),
            _field("u", "AccountFieldUserReferenceValue", userReferenceValues=["u_1"]),
            _field(
                "r",
                "AccountFieldAccountReferenceValue",
                accountReferenceValues=["te_2"],
            ),
        ],
    }

    assert flatten_account(account)["fields"] == {
        "s": "x",
        "n": 1.5,
        "b": False,
        "a": ["p", "q"],
        "d": "2026-01-02T03:04:05.000Z",
        "u": ["u_1"],
        "r": ["te_2"],
    }


def test_replaces_account_fields_and_keeps_other_properties() -> None:
    flattened = flatten_account({"id": "te_1", "name": "Acme", "accountFields": []})
    assert flattened == {"id": "te_1", "name": "Acme", "fields": {}}


def test_field_ids_keep_only_the_allowlist() -> None:
    account = {
        "accountFields": [
            _field("keep", "AccountFieldStringValue", stringValue="x"),
            _field("drop", "AccountFieldStringValue", stringValue="y"),
        ]
    }
    assert flatten_account(account, ["keep"])["fields"] == {"keep": "x"}
    assert flatten_account(account, [])["fields"] == {}


def test_skips_unsupported_values_and_handles_missing_fields() -> None:
    account = {"accountFields": [_field("odd", "SomethingNew", other=1)]}
    assert flatten_account(account)["fields"] == {}
    assert flatten_account({"id": "te_1"})["fields"] == {}
    assert flatten_account({"accountFields": None})["fields"] == {}


def test_the_last_value_wins_for_a_repeated_key() -> None:
    account = {
        "accountFields": [
            _field("k", "AccountFieldStringValue", stringValue="first"),
            _field("k", "AccountFieldStringValue", stringValue="second"),
        ]
    }
    assert flatten_account(account)["fields"] == {"k": "second"}


def test_does_not_change_the_input() -> None:
    account = {
        "id": "te_1",
        "accountFields": [_field("k", "AccountFieldStringValue", stringValue="v")],
    }
    flatten_account(account)
    assert "accountFields" in account and "fields" not in account
