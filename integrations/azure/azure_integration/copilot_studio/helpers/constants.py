DATAVERSE_API_PATH = "/api/data/v9.2"
DEFAULT_PAGE_SIZE = 100
# Cap error bodies so logs stay readable when the API returns a large payload.
ERROR_BODY_LIMIT = 500
# Lowercased pagination keys; casing differs between Microsoft APIs (`@odata.nextLink`, `@odata.nextlink`, `nextLink`).
NEXT_LINK_KEYS = frozenset({"@odata.nextlink", "nextlink"})
ENVIRONMENTS_API_PATH = "/environmentmanagement/environments"
ENVIRONMENTS_API_VERSION = "2022-03-01-preview"
RETRIEVE_CURRENT_ORGANIZATION_PATH = (
    "RetrieveCurrentOrganization(AccessType=@p1)"
    "?@p1=Microsoft.Dynamics.CRM.EndpointAccessType'Default'"
)