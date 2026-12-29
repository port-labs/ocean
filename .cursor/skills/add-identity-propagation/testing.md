# Testing identity propagation

Start from the fixtures in
[create-integration-action/testing.md](../create-integration-action/testing.md). This page covers
what identity propagation adds.

`validate-integration-change` doesn't help here: it validates syncing, not actions.

## Provider tests

Model these on `integrations/azure-devops/tests/azure_devops/oauth/test_registry.py`:

- The exact authorize URL, token URL and scopes, written out in the test. Comparing with the
  constant from the module under test proves nothing.
- `target` equals the integration type.
- Nothing is registered, and a warning is logged, when identity propagation is enabled but a setting
  is missing. Cover each required setting.
- Nothing is registered when `vault.type` is `VaultType.port`.
- Trailing slashes and self-hosted hosts, if the URLs come from a host setting.

## "Runs as the user" test, one per supported action

Run the real executor with a real client, and fake only the network. Checking that a mocked client
was used is not enough: it misses helpers and background tasks that fetch the shared client.

`pytest-httpx` replaces the transport underneath Ocean's retry layer, so it records every request:

```python
@pytest.mark.asyncio
async def test_runs_as_the_user(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(json=VENDOR_RESPONSE, is_reusable=True)

    with (
        patch(
            "<pkg>.actions.abstract_<name>_executor.resolve_user_token",
            AsyncMock(return_value="user-token"),
        ),
        patch("<pkg>.actions.<action>_executor.ocean") as mock_ocean,
    ):
        mock_ocean.port_client = mock_port_client
        await <Action>Executor().execute(make_run(...))

    requests = httpx_mock.get_requests()
    assert requests
    assert {r.headers["Authorization"] for r in requests} == {"Bearer user-token"}
```

- Give the integration's client a different, recognisable token, so a leak shows up in the
  assertion.
- `assert requests` matters. Without it the test passes when nothing was sent.
- Don't replace the client or its factory with a mock in this test.
- Wait for background tasks and streams to finish before asserting.
- If a call is meant to use the integration's credentials, assert that exact URL separately. Don't
  loosen the assertion for the rest.
- If the client uses an SDK that doesn't go through `httpx`, intercept that SDK's transport instead.

## Failure tests

- **401 with a user token:** `UserAuthRequiredError` reaches the caller of `execute`, and no request
  carries the integration's token. Cover each supported action that has its own `except`. Patching
  `resolve_user_token` skips the step that turns on core's 401 check, so call
  `set_user_token("user-token")` in the test before the client is created.
- **No identity propagation** (`resolve_user_token` returns `None`): the action still works with the
  integration's client.
- **Sign-in needed:** when `resolve_user_token` raises `UserAuthRequiredError`, it reaches the caller
  and nothing is sent to the vendor.
- **Two users:** if a cached method can be reached through a user's client, two different tokens get
  two different results. Use a real `InMemoryCacheProvider`, since a mocked cache hides the problem.
- **Completion webhook:** an event triggered by a user completes the run.
- **Cleanup:** the user's client is closed, including when the action fails.

## Check that the tests can fail

Temporarily make the per-run helper return the integration's client, and confirm that every "runs as
the user" test fails. A test that still passes isn't checking the credentials. Undo the change
afterwards.

## Live sign-in test

This needs a person, an OAuth app and a test user, so prepare it and ask the user to run it. Give
them the redirect URI, the app permissions from `KNOWLEDGE.md`, the settings to fill in, and a
workflow node with `enableIdentityPropagation` set to `true`.

For self-hosted Ocean, the redirect URI is `{OCEAN__BASE_URL}/v1/oauth-broker/callback`. The base URL
must be publicly reachable, for example through a tunnel. The default vault is AWS Secrets Manager.
For LocalStack, set `OCEAN__IDENTITY_PROPAGATION__VAULT__ENDPOINT_URL`.

1. The first run pauses for sign-in, then resumes and succeeds.
2. The vendor's audit log, or the resource that was created, shows the user and not the integration.
3. A second run doesn't ask again.
4. A run after the access token expires doesn't ask again. This proves that refresh works.
5. After the user revokes the app's access in the vendor, the next run asks them to sign in again.
6. A user without permission gets the vendor's error, not a success through the integration.

If it can't be run, report the live test as **not run**. Unit tests can't prove that the vendor
accepts the scopes or returns a refresh token.
