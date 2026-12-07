from port_ocean.core.integrations.base import BaseIntegration

from settings import FixtureConfig


class FixtureIntegration(BaseIntegration):
    IntegrationConfigClass = FixtureConfig
