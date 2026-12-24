"""Small in-memory rate limiters (abuse protection).

How a sliding window works: for each key (for example a client IP) we keep
the times of its recent requests. A new request is allowed if fewer than
``limit`` of them happened in the last ``window`` seconds. Old times are
dropped as they leave the window.

Limits (configurable, see Settings and D-032):

- login: attempts per IP per minute, and FAILED attempts per (IP, email)
  per 15 minutes. Keying failures on IP + email stops password guessing
  without letting a stranger lock a real user out of their account;
- registration: per IP per hour;
- POST /api/eval/token: per IP per minute, set high enough for automated
  evaluation runs (about 40 tokens for the official intents);
- messages to the ordering agent: per USER per minute (each one costs money).

Scope and limits of this design: counters live in this process's memory.
With several server processes each keeps its own counters, and a restart
clears them. That is acceptable for one small instance; a shared store
(e.g. Redis) would be the next step if the app is scaled out.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Hashable
from dataclasses import dataclass

from app.core.config import Settings
from app.core.errors import AppError

MAX_TRACKED_KEYS = 50_000  # memory cap: the oldest key is forgotten beyond this


class RateLimitExceededError(AppError):
    status_code = 429
    code = "rate_limited"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            "Too many requests. Please wait and try again.",
            headers={"Retry-After": str(retry_after_seconds)},
        )
        self.retry_after_seconds = retry_after_seconds


class SlidingWindowLimiter:
    def __init__(
        self,
        limit: int,
        window_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = MAX_TRACKED_KEYS,
    ) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit must be >= 1 and window_seconds > 0")
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._max_keys = max_keys
        self._events: dict[Hashable, deque[float]] = {}
        # FastAPI runs sync endpoints in a thread pool: guard shared state.
        self._lock = threading.Lock()

    def _recent(self, key: Hashable, now: float) -> deque[float]:
        events = self._events.get(key)
        if events is None:
            if len(self._events) >= self._max_keys:
                self._events.pop(next(iter(self._events)))  # forget the oldest key
            events = self._events[key] = deque()
        while events and events[0] <= now - self.window:
            events.popleft()
        return events

    def _retry_after(self, events: deque[float], now: float) -> int:
        return max(1, math.ceil(events[0] + self.window - now))

    def check(self, key: Hashable) -> None:
        """Raise RateLimitExceededError if ``key`` is already at its limit (records nothing)."""
        with self._lock:
            now = self._clock()
            events = self._recent(key, now)
            if len(events) >= self.limit:
                raise RateLimitExceededError(self._retry_after(events, now))

    def hit(self, key: Hashable) -> None:
        """Record one event for ``key``, or raise RateLimitExceededError if over the limit."""
        with self._lock:
            now = self._clock()
            events = self._recent(key, now)
            if len(events) >= self.limit:
                raise RateLimitExceededError(self._retry_after(events, now))
            events.append(now)

    def record(self, key: Hashable) -> None:
        """Record one event without checking (e.g. a failed login)."""
        with self._lock:
            now = self._clock()
            self._recent(key, now).append(now)

    def reset(self, key: Hashable) -> None:
        with self._lock:
            self._events.pop(key, None)


@dataclass
class RateLimiters:
    """One set of limiters per app instance (tests get fresh ones per app)."""

    login_attempts: SlidingWindowLimiter
    login_failures: SlidingWindowLimiter
    registrations: SlidingWindowLimiter
    eval_tokens: SlidingWindowLimiter
    agent_messages: SlidingWindowLimiter

    @classmethod
    def from_settings(cls, settings: Settings) -> "RateLimiters":
        return cls(
            login_attempts=SlidingWindowLimiter(settings.login_attempts_per_minute, 60),
            login_failures=SlidingWindowLimiter(settings.login_failures_per_account, 15 * 60),
            registrations=SlidingWindowLimiter(settings.registrations_per_hour, 60 * 60),
            eval_tokens=SlidingWindowLimiter(settings.eval_tokens_per_minute, 60),
            agent_messages=SlidingWindowLimiter(settings.agent_messages_per_minute, 60),
        )
