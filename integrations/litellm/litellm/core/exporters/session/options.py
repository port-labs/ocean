from litellm.core.exporters.agent_usage.options import ListAgentUsageOptions


class ListSessionOptions(ListAgentUsageOptions):
    include_content: bool = False
