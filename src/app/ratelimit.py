"""Count recent requests for each key and say when one has sent too many."""

import time
from collections import defaultdict, deque
from threading import Lock


class RateLimiter:
    """Allow each key `limit` requests in any `window` seconds."""

    def __init__(self, limit: int, window: float) -> None:
        self.limit = limit
        self.window = window
        self.times: defaultdict[str, deque[float]] = defaultdict(deque)
        self.lock = Lock()  # requests can arrive at the same moment

    def allow(self, key: str, now: float | None = None) -> bool:
        """Note a request from `key`. Return False if it is over the limit."""
        now = time.monotonic() if now is None else now
        with self.lock:
            recent = self.times[key]
            while recent and now - recent[0] >= self.window:
                recent.popleft()  # too old to count any more
            if len(recent) >= self.limit:
                return False
            recent.append(now)
            return True
