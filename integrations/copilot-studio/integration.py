from port_ocean.core.handlers.port_app_config.api import APIPortAppConfig
from port_ocean.core.integrations.base import BaseIntegration

from copilot_studio.config.port_app_config import CopilotStudioPortAppConfig


class CopilotStudioIntegration(BaseIntegration):
    class AppConfigHandlerClass(APIPortAppConfig):
        CONFIG_CLASS = CopilotStudioPortAppConfig
