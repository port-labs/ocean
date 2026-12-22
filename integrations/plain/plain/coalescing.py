import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any


class _KeyState:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.requested = 0
        self.covered = 0
        self.result: dict[str, Any] = {}
        self.users = 0


class CoalescedFetcher:
    """Share one fetch between bursts of requests for the same key.

    Plain can send many events for one account in a row (for example when a
    HubSpot sync updates several fields). Only one fetch per key runs at a time.
    Requests that arrive while it runs are all served by a single follow-up
    fetch, which starts after they arrived, so none of them sees stale data.
    """

    def __init__(self) -> None:
        self._states: dict[str, _KeyState] = {}

    async def fetch(
        self, key: str, loader: Callable[[], Awaitable[dict[str, Any]]]
    ) -> dict[str, Any]:
        state = self._states.setdefault(key, _KeyState())
        state.users += 1
        state.requested += 1
        arrival = state.requested
        try:
            async with state.lock:
                if state.covered < arrival:
                    started_with = state.requested
                    state.result = await loader()
                    state.covered = started_with
                return deepcopy(state.result)
        finally:
            state.users -= 1
            if state.users == 0:
                self._states.pop(key, None)
