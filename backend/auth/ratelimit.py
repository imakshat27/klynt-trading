"""In-memory login throttling (brute-force protection for a publicly reachable instance).

Failures are counted per client IP and per email inside a sliding window. Once either key
reaches the limit, further attempts are refused until old failures age out. State lives in
the API process, which is enough for a single-instance self-hosted deployment.
"""

import threading
import time
from collections import defaultdict, deque


class LoginThrottle:
    def __init__(self, max_failures: int = 5, window_seconds: int = 900) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures[key]
        while q and q[0] <= now - self.window:
            q.popleft()
        return q

    def retry_after(self, *keys: str) -> int:
        """Seconds until an attempt is allowed again; 0 if allowed now."""
        now = time.monotonic()
        with self._lock:
            waits = []
            for key in keys:
                q = self._prune(key, now)
                if len(q) >= self.max_failures:
                    waits.append(int(q[0] + self.window - now) + 1)
            return max(waits, default=0)

    def record_failure(self, *keys: str) -> None:
        now = time.monotonic()
        with self._lock:
            for key in keys:
                self._prune(key, now).append(now)

    def reset(self, *keys: str) -> None:
        with self._lock:
            for key in keys:
                self._failures.pop(key, None)

    def reset_all(self) -> None:
        with self._lock:
            self._failures.clear()
