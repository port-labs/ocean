import re

_HEX_ID = re.compile(r"^[0-9a-f]{32}$")


def normalize_id(value: str) -> str:
    """Notion accepts ids with or without dashes and returns them dashed and
    lower case. Comparing ids needs one form, so this gives Notion's."""
    compact = value.strip().replace("-", "").lower()
    if not _HEX_ID.match(compact):
        return value.strip()
    return (
        f"{compact[:8]}-{compact[8:12]}-{compact[12:16]}-"
        f"{compact[16:20]}-{compact[20:]}"
    )
