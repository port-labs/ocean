from port_ocean.context.ocean import ocean
from port_ocean.config.dynamic import (
    IntegrationSettingsModel,
    NoTrailingSlashUrl,
    config_field,
)


class GitlabConfig(IntegrationSettingsModel):
    gitlab_token: str = config_field(
        name="gitlabToken",
        required=True,
        description="The Gitlab token to authenticate with the Gitlab API.",
        sensitive=True,
    )

    gitlab_host: NoTrailingSlashUrl = config_field(
        name="gitlabHost",
        required=False,
        description="The host of the Gitlab instance. If not specified, the default will be https://gitlab.com.",
        default="https://gitlab.com",
    )

    identity_oauth_client_id: str | None = config_field(
        name="identityOauthClientId",
        required=False,
        description="Client ID of the GitLab OAuth app used so workflow actions run as the triggering user. Authorize and token URLs are derived from gitlabHost. Set the callback to {OCEAN__BASE_URL}/v1/oauth-broker/callback.",
        title="Identity propagation OAuth client ID",
        sensitive=True,
        default=None,
    )

    identity_oauth_client_secret: str | None = config_field(
        name="identityOauthClientSecret",
        required=False,
        description="Client secret of the GitLab OAuth app used so workflow actions run as the triggering user.",
        title="Identity propagation OAuth client secret",
        sensitive=True,
        default=None,
    )


def settings() -> GitlabConfig:
    return ocean.settings_as(GitlabConfig)
