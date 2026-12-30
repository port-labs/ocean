---
name: add-identity-propagation
description: |
  Add identity propagation to an Ocean integration that already has actions, so workflow
  integration actions run as the user who triggered them instead of as the integration. Use when
  asked to add or extend identity propagation, run an integration's actions as the triggering
  user, use the user's own OAuth token in actions, or add `identityOauth*` settings.

  Required argument: integration (directory under `integrations/`)
  Optional arguments: which actions to support, task_id (branch name)
---

# Add identity propagation

With identity propagation, an action calls the third party with the triggering user's OAuth token.
Core already verifies the run, stores and refreshes tokens, and pauses the run for sign-in. An
integration supplies three things: an OAuth provider, a client that can use a user's token, and
executors that use that client.

**The failure to avoid is a silent one:** an action that succeeds as the integration when the user
asked for it to run as them. Most rules below exist to prevent that.

This skill covers the integration and the self-hosted flow. **Hosted by Port** installations also
need the provider registered by Port. Say so in your summary if nobody is handling that part.

## References

Read the code, not only this skill. When they disagree, the code wins.

| Integration | Look here for |
| --- | --- |
| `azure-devops` | An extra URL setting, a lazily built client, one auth provider per client |
| `gitlab-v2` ([#4167](https://github.com/port-labs/ocean/pull/4167)) | URLs from an existing host setting, turning off token refresh |
| `github` ([#4166](https://github.com/port-labs/ocean/pull/4166)) | Clients per organization, integration-only actions, a completion webhook fix |

Core, in `port_ocean/identity_propagation/`: `token_exchanger.py` (`resolve_user_token`),
`user_token.py` (`UserTokenTransport`) and `oauth_broker/providers.py` (`OAuth2Provider`).

## Workflow

```
- [ ] Step 1: Check that it applies
- [ ] Step 2: Record the provider facts and get them confirmed
- [ ] Step 3: Make the client work with a user's token
- [ ] Step 4: Add the settings
- [ ] Step 5: Register the OAuth provider
- [ ] Step 6: Move the actions onto the per-run client
- [ ] Step 7: Check completion webhooks
- [ ] Step 8: Tests
- [ ] Step 9: Update this skill with what you learned
```

### Step 1: Check that it applies

Both must be true:

- `.port/spec.json` has `"actionsProcessingEnabled": true`.
- The integration registers executors with `ocean.register_action_executor(...)`.

If either is false, **stop and tell the user**. There is nothing to run as a user yet, and which
action to add first is a separate decision. Don't add an action as part of this work.

### Step 2: Record the provider facts and get them confirmed

Follow [provider-facts.md](provider-facts.md) before writing code. It produces an "Identity
propagation" section in `integrations/<name>/KNOWLEDGE.md`, with a source link for every fact.

Show the user the facts, the actions you plan to support, and every `UNKNOWN`. Wait for their
answer before Step 3.

### Step 3: Make the client work with a user's token

Find how the client gets its credentials, then pick the matching case:

| The client | What to do |
| --- | --- |
| Accepts a token or auth object | Build a second client with the user's token |
| Accepts a token, but can replace it with the integration's (for example on a 401) | Also turn that off for user clients, like GitLab's `disable_token_refresh()` |
| Creates its own credentials internally | First let it accept credentials from outside, with today's behaviour as the default. Suggest a separate PR: it is a refactor with its own tests |

Then add **one** helper to the integration's abstract executor. It returns a client with the user's
token when `resolve_user_token(run)` returns one, and the integration's client otherwise. Name and
shape it to fit the integration: `_api_client_for_run` is an async context manager in `gitlab-v2`
and `azure-devops`, and `_rest_client_for_org` takes an organization in `github`.

Let errors from `resolve_user_token` propagate. They pause the run for sign-in or fail it, so
catching them and continuing with the integration's client is the silent failure described above.

A stored token can also be rejected later, for example after the user revokes it. Core turns a 401
into `UserAuthRequiredError`, which pauses the run for sign-in, only when the user's client:

- Is an `OceanAsyncClient` created after `resolve_user_token` returns, without its own `transport`.
- Sends the token as exactly `Authorization: Bearer <token>`.

If it can't meet both, for example because it uses a vendor SDK, raise `UserAuthRequiredError` from
the integration when the vendor rejects the user's token. Do the same if the vendor signals it with
something other than a 401 and can't be told to return one. `azure-devops` can redirect to a sign-in
page, so its `BearerAuthProvider` sends a header that turns the redirect off.

Then check what clients share with each other:

- **The shared client.** Never set a user's token on it, not even temporarily. Runs are concurrent.
- **Caches.** `cache_coroutine_result` and `cache_iterator_result` leave `self` out of the cache
  key, and entries outlive the run. A cached method called through a user's client can return data
  fetched with someone else's token. Don't call cached methods through a user's client, or put
  something specific to the credential in the key. Never put the raw token in it.
- **Rate limits.** Pass `centralized_rate_limit=False` to user clients where it is supported. Scope
  any other limiter per credential. A user's quota is not the integration's.
- **Connections.** Close the user's client after the run if it owns its connections. Check for more
  than one HTTP client, for example a separate one for streaming.

### Step 4: Add the settings

Copy the shape of the `identityOauth*` entries in the `azure-devops` or `gitlab-v2` spec. All are
`"required": false`.

| Setting | Mark as `sensitive`? |
| --- | --- |
| `identityOauthClientId` | Yes |
| `identityOauthClientSecret` | Yes |
| Anything used to build the OAuth URLs, such as `identityOauthTenantId` | **No.** Define the setting, but leave out `sensitive` |

Hosted installations read URL inputs as plain values, while a sensitive setting holds the *name* of
a secret. If the integration already has the value in a sensitive setting, add a new
`identityOauth*` one instead of reusing it. Values must be strings.

If the URLs come from an existing host setting, as with `gitlabHost`, don't add another one.

If Hosted by Port customers install the integration through Port's shared OAuth app, also add
`identityOauthUsePortApp`, like `gitlab-v2`: a `boolean` setting that defaults to `false`, with a
description that says it applies only to Hosted by Port. Set it to `"true"` under
`saas.oauthConfiguration.valuesOverride.integrationSpec`, which turns it on for installations that
use the shared app. Keep the client ID and secret settings: self-hosted installations need them, and
so do hosted customers who bring their own app.

The setting is a no-op on self-hosted installations. Optionally log that it's ignored when it is on
and the credentials are missing, as `gitlab-v2` does in its Step 5 warning.

### Step 5: Register the OAuth provider

Add `<pkg>/oauth/registry.py` with `register_oauth_provider()`, modelled on an existing one. It must:

1. Do nothing when `ocean.config.identity_propagation.vault.type == VaultType.port`. Optionally log at
   info level that registration is handled externally, as the existing integrations do.
2. Do nothing when credentials are missing, and log a warning if identity propagation is enabled.
3. Otherwise register one `OAuth2Provider` with `target=ocean.config.integration.type`.

`integration.type` comes from `name` in `pyproject.toml`, not the directory name: the `github`
directory has the type `github-ocean`.

Call it next to where the action executors are registered. If that is inside a function with early
returns, call it before all of them. Settings that turn off syncing must not turn this off.

There is **one provider and one scope string per integration**. If the actions call APIs that need
different tokens, support the actions of one API and list the rest as unsupported.

### Step 6: Move the actions onto the per-run client

For each supported action, trace **every** third-party call it makes, not only those in the
executor file:

- Helpers, exporters and utilities that build or fetch a client themselves.
- Background tasks and streams that outlive `execute`. They need the user's client passed in, and
  it must stay open until they finish.
- Lookups before the main call, such as resolving a name to an ID.

To find them, search for every place the integration's client is created or fetched, then follow
which ones an action can reach.

Then check every `except` around those calls. A broad `except Exception` also catches
`UserAuthRequiredError`, so the run fails, or reports a partial result, instead of pausing for
sign-in. Put `except UserAuthRequiredError: raise` before it, as `github`'s
`dispatch_workflow_executor.py` does.

If an action can't use a user's token, give it an explicit integration-only override with the
reason in its docstring, like `AbstractExternalCustomPropertiesExecutor` in `github`. Do the same
for a single call inside a supported action that must stay on the integration's credentials, such
as refreshing the catalog. Report every one of these to the user.

If only part of an action can move, leave the whole action unsupported. Half as the user and half
as the integration is worse than either.

### Step 7: Check completion webhooks

An action with a `WEBHOOK_PROCESSOR_CLASS` completes when an event arrives. Check whether that
processor filters on who triggered the external run. With a user's token that is the user, so a
filter for the integration's account skips the event and the run never completes.

`github`'s `dispatch_workflow_webhook_processor.py` shows the fix. Keep matching the event to its
run by external ID.

Also check any code that finds the external run by polling for the integration's account.

### Step 8: Tests

Follow [testing.md](testing.md). Every supported action needs a "runs as the user" test. Run
`make test` from the integration directory.

If imports from `port_ocean` fail, the integration's virtualenv has an older core. Run
`make install/local-core`, and don't commit the environment changes it makes.

### Step 9: Update this skill with what you learned

Look back at the work, including review comments and the live test if they came later. Look for:

- Something this skill got wrong, or that no longer matches the code.
- A problem it didn't warn about, or a question the user had to answer that it should have raised.
- A client, credential or webhook pattern that none of the reference integrations has.

Then put each finding where it belongs:

| The finding | Where it goes |
| --- | --- |
| Would help with a **different** integration | This skill: fix or extend the step it belongs to |
| True only for this vendor or integration | `integrations/<name>/KNOWLEDGE.md` |
| A bug in core or another integration | Tell the user. Don't write a workaround into the skill |

- Add only what you confirmed in the code, a test or the vendor's docs. Leave out guesses.
- Write the general rule, with the integration as a short example at most.
- Edit the existing text instead of adding a list of lessons at the end. Remove what is out of date.
- Add the integration to the References table only if it shows something the others don't.
- This repository is public. Leave out customer names, credentials and internal Port details.

Show the user the changes and the reason for each. If there is nothing to add, say so and change
nothing.

## Summary to give the user

- Supported actions, and unsupported ones with the reason for each.
- Calls that still use the integration's credentials, with the reason.
- Remaining `UNKNOWN` facts.
- Test results, and whether the live sign-in test ran. If it didn't, say **not run**.
- Whether Hosted by Port registration is still needed.
- What you changed in this skill and why, or that nothing needed changing.

## Checklist

- [ ] Every provider fact in `KNOWLEDGE.md` has a source link or is marked `UNKNOWN`
- [ ] No user token is ever set on a shared client
- [ ] A rejected user token pauses the run for sign-in, and never retries with the integration's credentials
- [ ] No broad `except` in a supported action catches `UserAuthRequiredError`
- [ ] No cached method is reached through a user's client without a per-credential key
- [ ] URL settings are not `sensitive`; the client ID and secret are
- [ ] The provider is registered before any early return, and is a no-op for `VaultType.port`
- [ ] Every third-party call in each supported action uses the per-run client, or is a listed exception
- [ ] Completion webhooks don't depend on the integration being the actor
- [ ] Each supported action has a "runs as the user" test
