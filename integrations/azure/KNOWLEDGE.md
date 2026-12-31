# Azure integration knowledge

## Identity propagation

Used by the Copilot Studio action `trigger_copilot_agent`. Facts were read from the vendor docs
on 2026-12-30. A self-hosted live test the same day covered sign-in and one agent reply.

### OAuth (Microsoft Entra ID, public cloud)

| Fact | Value | Source |
| --- | --- | --- |
| Authorize / token URL | `https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize` and `/token` | [auth code flow][code] |
| Scopes | `https://api.powerplatform.com/CopilotStudio.Copilots.Invoke offline_access`. Sign-in with this string worked in the live test | [Copilot Studio SDK guide][sdk] |
| Refresh token | Only with `offline_access` | [OIDC scopes][oidc] |
| `expires_in` | Returned | [auth code flow][code] |
| New refresh token on refresh | Yes; replace the old one | [auth code flow][code] |
| Client authentication | Client ID and secret in the form body | [auth code flow][code] |
| PKCE | S256 supported and recommended, also for confidential clients | [auth code flow][code] |
| Rejected token | 401 assumed: `UNKNOWN` | |
| App setup | Single-tenant app, delegated Power Platform API permission `CopilotStudio.Copilots.Invoke`, web redirect URI. The user needs the agent shared with them | [Copilot Studio SDK guide][sdk] |

### Calls

The action calls the agent through Microsoft's Python SDK,
[`microsoft-agents-copilotstudio-client`][pypi] 1.11.0. One live agent replied; which harness it uses
was not recorded. Token refresh, a revoked token and the hosted flow are not verified.

The SDK drops the HTTP status of a failed request and reads a private conversation ID from a
response header. The client passes `raise_for_status` to keep the status, and reads
`_current_conversation_id` for agents without a greeting. Check both when upgrading.

### Limits

- One provider and one scope per integration, so the token is only valid for Copilot Studio.
  Foundry actions cannot run as the user.
- Public cloud only.
- Workflow runs only. A reply that needs a sign-in card or has no text fails the run.

[code]: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow
[oidc]: https://learn.microsoft.com/en-us/entra/identity-platform/scopes-oidc
[sdk]: https://learn.microsoft.com/en-us/microsoft-copilot-studio/agents-experience/integrate-copilot-studio-web-native-apps
[pypi]: https://pypi.org/project/microsoft-agents-copilotstudio-client/
