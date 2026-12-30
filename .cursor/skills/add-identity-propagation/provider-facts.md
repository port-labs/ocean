# Provider facts

Record what the vendor's official docs say before writing code. The self-hosted provider, the Hosted
by Port provider and the docs page are all written from this record, so a wrong value here is wrong
in three places.

Use the evidence rules in
[api-evidence.md](../create-ocean-integration/references/api-evidence.md): official docs only, a
source link for every fact, and `UNKNOWN` plus a question to the user instead of a guess. Existing
integrations are examples of structure, not evidence about another vendor.

## What to find out

### OAuth

| Fact | Why it matters |
| --- | --- |
| Authorize and token URLs, including tenant, regional and self-hosted variants | They decide which settings are needed |
| Scopes, the least each action needs, and the permission's name in the vendor's console | There is one scope string per integration |
| Whether one access token covers every API the actions call | If not, some actions must be unsupported |
| What makes the vendor return a refresh token: a scope, a parameter or an app setting | Without one, users sign in again at every expiry. Hosted by Port refuses the sign-in |
| Whether the token response includes `expires_in`, and what enables it | Hosted by Port refuses the sign-in without it |
| Whether a refresh response includes a **new** refresh token | Self-hosted Ocean stores the response as is. If the vendor omits it, the stored one is lost and the user signs in again at the next expiry |
| What the API returns for an expired or revoked user token: a 401, a redirect to a sign-in page, or something else | Core asks the user to sign in again only on a 401 |
| What a refresh request must contain | Both flows send `scope` and no `redirect_uri` |
| Which accounts can sign in, such as work accounts only, one tenant only, or an active SSO session | Users outside that group can't run the actions, so it goes in the docs |
| Announced changes to any of this, with their dates | A fact that is true today can break new apps next month |
| PKCE: is S256 accepted, and is PKCE required for apps with a client secret? | Hosted by Port sends S256. Self-hosted Ocean sends no PKCE |
| How the token endpoint authenticates the app | `OAuth2Provider` sends the client ID and secret in a form-encoded body. It doesn't support HTTP Basic or JSON |
| Extra authorize parameters the vendor requires, such as an audience | `OAuth2Provider` can't send any |
| Redirect URI rules, such as HTTPS only, exact match or `localhost` allowed | Needed for setup and for the live test |

If the vendor needs something `OAuth2Provider` doesn't support, **stop and tell the user**. That is
a core change that affects every integration, not something to work around in one.

### Each action

| Fact | Why it matters |
| --- | --- |
| Which API and client each of its calls uses | Shows what has to move, and which token it needs |
| Whether each endpoint accepts a user token | Some accept only app or installation tokens |
| The role or permission the user needs | Goes in the docs, and in the live test |

### App setup

What a customer creates in the vendor's console, which permissions they add, and whether an
administrator has to approve them. The docs page reuses this.

## Check the live vendor too

If the vendor publishes OpenID Connect discovery, compare your URLs with it:

```bash
curl -s https://<issuer>/.well-known/openid-configuration \
  | jq '{authorization_endpoint, token_endpoint, scopes_supported, code_challenge_methods_supported}'
```

- A URL that differs from the docs is a question for the user, not a choice for you to make.
- A missing field proves nothing. Many vendors leave out API scopes and PKCE support, so those still
  come from the docs.
- No discovery document is fine. Note that you checked.

## Template

Add this to `integrations/<name>/KNOWLEDGE.md`. If the file doesn't exist, create it with only this
section. The repository is public, so leave out customer names, tenant IDs and credentials.

```markdown
## Identity propagation

Checked against the vendor docs on <YYYY-MM-DD>.

- Integration type: `<name from pyproject.toml>`
- Authorize URL: `<url>` - Source: <link>
- Token URL: `<url>` - Source: <link>
- Live discovery: <matches | differs: how | not published>
- URL settings: <new or existing setting, and why>
- Scopes: `<exact scope string>` - Source: <link>
- Token coverage: <the APIs one access token covers> - Source: <link>
- Refresh token: <what makes the vendor issue one, and whether refreshing returns a new one> - Source: <link>
- Refresh request: <accepts `scope`? requires `redirect_uri`?> - Source: <link>
- Rejected token: <401 | other, and how to make it a 401> - Source: <link>
- Expiry: <access token lifetime, and whether `expires_in` is returned> - Source: <link>
- Who can sign in: <account types and restrictions> - Source: <link>
- Announced changes: <none found | what and when> - Source: <link>
- PKCE: <S256 accepted? required for apps with a secret?> - Source: <link>
- App authentication at the token endpoint: <form body | other> - Source: <link>
- Extra authorize parameters: <none | list> - Source: <link>
- Redirect URI rules: <rules> - Source: <link>
- App setup: <permissions to add, and whether an administrator must approve> - Source: <link>

| Action | API and client | Accepts a user token | Role the user needs | Supported | Source |
| --- | --- | --- | --- | --- | --- |
| `<action>` | <API, client class> | <yes / no / UNKNOWN> | <role> | <yes / no: reason> | <link> |

Open questions:

- <every UNKNOWN above>
```

List every action in the spec, including the ones you won't support.
