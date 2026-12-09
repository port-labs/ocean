from jfrog.core.live_events import REPOSITORY_CRITERIA, LiveEvents

DOCKER_LIVE_EVENTS = LiveEvents(
    key="docker",
    domain="docker",
    event_types=("pushed", "deleted", "promoted"),
    criteria=REPOSITORY_CRITERIA,
)

# Xray finished scanning an artifact: refreshes a tag's issue counts and its
# vulnerabilities. Project admins can't subscribe to Xray events.
XRAY_SCAN_LIVE_EVENTS = LiveEvents(
    key="xray-scan",
    domain="xray_scan_status",
    event_types=("done",),
    project_scoped=False,
)
