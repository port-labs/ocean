from jfrog.core.live_events import REPOSITORY_CRITERIA, LiveEvents

# Files the artifact kind doesn't sync, as Ant patterns on the path in the
# repository: Docker layers and manifests (images are covered by Docker
# events) and package-manager metadata folders such as `.npm`.
ARTIFACT_EXCLUDE_PATTERNS = ["**/sha256__*", "**/*manifest.json", ".*/**"]

ARTIFACT_LIVE_EVENTS = LiveEvents(
    key="artifact",
    domain="artifact",
    event_types=("deployed", "deleted", "moved", "copied"),
    criteria={**REPOSITORY_CRITERIA, "excludePatterns": ARTIFACT_EXCLUDE_PATTERNS},
)
