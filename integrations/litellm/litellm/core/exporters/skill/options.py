from litellm.core.exporters.abstract_exporter import BaseOptions


class ListSkillOptions(BaseOptions):
    page_size: int = 1000
