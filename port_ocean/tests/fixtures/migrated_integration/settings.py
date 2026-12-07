from port_ocean.config.dynamic import (
    IntegrationConfigModel,
    NoTrailingSlashUrl,
    config_field,
)


class FixtureConfig(IntegrationConfigModel):
    fixture_token: str = config_field(
        name="fixtureToken",
        required=True,
        description="The token used to authenticate.",
        sensitive=True,
    )
    fixture_host: NoTrailingSlashUrl = config_field(
        name="fixtureHost",
        required=False,
        description="The host of the instance.",
        default="https://example.com",
    )
