DEFAULT_POWER_PLATFORM_API_HOST = "https://api.powerplatform.com"
DATAVERSE_API_PATH = "/api/data/v9.2"
DEFAULT_PAGE_SIZE = 100
# Cap error bodies so logs stay readable when the API returns a large payload.
ERROR_BODY_LIMIT = 500
# Lowercased pagination keys; casing differs between Microsoft APIs (`@odata.nextLink`, `@odata.nextlink`, `nextLink`).
NEXT_LINK_KEYS = frozenset({"@odata.nextlink", "nextlink"})
