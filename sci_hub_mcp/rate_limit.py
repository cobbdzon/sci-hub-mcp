"""Request throttling and retry/backoff helpers."""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from typing import TypeVar

import requests

from .errors import RetryableError

T = TypeVar("T")


class RateLimiter:
    """Thread-safe minimum-interval limiter."""

    def __init__(
        self,
        interval: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = float(interval)
        self._clock = clock
        self._sleep = sleep
        self._next_at = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        """Block until the next request slot is available."""
        if self._interval <= 0:
            return
        while True:
            with self._lock:
                now = self._clock()
                wait = self._next_at - now
                if wait <= 0:
                    self._next_at = now + self._interval
                    return
            self._sleep(wait)


def retry_with_backoff(
    fn: Callable[[], T],
    *,
    retries: int = 2,
    base: float = 1.0,
    max_delay: float = 30.0,
    jitter: Callable[[], float] = random.random,
    sleep: Callable[[float], None] = time.sleep,
    retry_on: tuple[type[BaseException], ...] = (
        RetryableError,
        requests.RequestException,
    ),
) -> T:
    """Call ``fn`` up to ``retries + 1`` times, backing off on transient errors."""
    attempt = 0
    while True:
        try:
            return fn()
        except retry_on as exc:
            if attempt >= retries:
                raise
            retry_after = getattr(exc, "retry_after", None)
            if retry_after is not None:
                delay = min(float(retry_after), max_delay)
            else:
                delay = min(max_delay, base * (2**attempt)) * jitter()
            sleep(delay)
            attempt += 1
