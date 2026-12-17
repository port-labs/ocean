from jfrog.core.live_events import LiveEvents

BUILD_LIVE_EVENTS = LiveEvents(
    key="build",
    domain="build",
    event_types=("uploaded", "deleted", "promoted"),
    criteria={
        "anyBuild": True,
        "selectedBuilds": [],
        "includePatterns": [],
        "excludePatterns": [],
    },
)
