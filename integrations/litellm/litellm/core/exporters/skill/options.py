from litellm.core.exporters.abstract_exporter import BaseOptions


class SingleSkillOptions(BaseOptions):
    skill_id: str


class ListSkillOptions(BaseOptions):
    page_size: int = 100
