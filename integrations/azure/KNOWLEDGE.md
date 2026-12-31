# Azure integration notes

## Identity propagation

Checked against the vendor docs on 2026-12-24.

- Integration type: `azure`
- Authorize URL: `https://login.microsoftonline.com/{tenantId}/oauth2/v2.0/authorize` - Source: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow
- Token URL: `https://login.microsoftonline.com/{tenantId}/oauth2/v2.0/token` - Source: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow
- Live discovery: matches common Entra v2 endpoints for the tenant (not published per-tenant)
- URL settings: `identityOauthTenantId` (separate from sensitive `azureTenantId` used for service principal sync)
- Scopes: `https://ai.azure.com/.default offline_access` - Source: https://learn.microsoft.com/en-us/azure/foundry/concepts/authentication-authorization-foundry and https://learn.microsoft.com/en-us/entra/identity-platform/scopes-oidc
- Token coverage: Microsoft Foundry project data-plane APIs (`https://ai.azure.com/.default`) - Source: https://learn.microsoft.com/en-us/azure/foundry/concepts/authentication-authorization-foundry
- Refresh token: request `offline_access` on authorize - Source: https://learn.microsoft.com/en-us/entra/identity-platform/scopes-oidc
- Refresh request: accepts `scope`; no `redirect_uri` required on refresh - Source: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow
- Expiry: access tokens are short-lived; Entra returns `expires_in` on token and refresh responses - Source: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow
- Who can sign in: users in the tenant who can consent to the app and hold Foundry RBAC on the target resources (for example **Cognitive Services User**) - Source: https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/configure-entra-id
- Announced changes: none found
- PKCE: Entra supports S256 (`code_challenge_methods_supported` includes `S256` on the common v2 discovery document) - Source: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow
- App authentication at the token endpoint: form-encoded body with `client_id` and `client_secret` - Source: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow
- Extra authorize parameters: none required for Foundry data-plane access
- Redirect URI rules: HTTPS Web redirect, exact match - Source: https://learn.microsoft.com/en-us/entra/identity-platform/reply-url
- App setup: register a Web app; add delegated permission to call Foundry (`https://ai.azure.com/.default`); grant admin consent when required - Source: https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/configure-entra-id

| Action | API and client | Accepts a user token | Role the user needs | Supported | Source |
| --- | --- | --- | --- | --- | --- |
| `create_agent` | Foundry data plane, `FoundryHttpClient` | yes | Cognitive Services User (or higher) on the project | yes | https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/configure-entra-id |
| `update_agent` | Foundry data plane, `FoundryHttpClient` | yes | Cognitive Services User (or higher) on the project | yes | https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/configure-entra-id |
| `delete_agent` | Foundry data plane, `FoundryHttpClient` | yes | Cognitive Services User (or higher) on the project | yes | https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/configure-entra-id |
| `invoke_agent` | Foundry data plane, `FoundryHttpClient` | yes | Cognitive Services User (or higher) on the project | yes | https://learn.microsoft.com/en-us/azure/foundry/concepts/authentication-authorization-foundry |
| `invoke_model` | Foundry data plane, `FoundryHttpClient` | yes | Cognitive Services User (or higher) on the project | yes | https://learn.microsoft.com/en-us/azure/foundry/concepts/authentication-authorization-foundry |
| `cancel_response` | Foundry data plane, `FoundryHttpClient` | yes | Cognitive Services User (or higher) on the project | yes | https://learn.microsoft.com/en-us/azure/foundry/concepts/authentication-authorization-foundry |
| `deploy_model_deployment` | Azure ARM, `FoundryArmClient` | no | requires `https://management.azure.com` delegated access, not the Foundry sign-in scope | no: ARM management plane | https://learn.microsoft.com/en-us/azure/foundry/concepts/authentication-authorization-foundry |
| `delete_model_deployment` | Azure ARM, `FoundryArmClient` | no | requires `https://management.azure.com` delegated access, not the Foundry sign-in scope | no: ARM management plane | https://learn.microsoft.com/en-us/azure/foundry/concepts/authentication-authorization-foundry |

Open questions:

- none
