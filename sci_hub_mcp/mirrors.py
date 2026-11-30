"""Mirror selection, health tracking and failure cooldowns."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from .errors import AllMirrorsUnavailable


@dataclass
class MirrorState:
    url: str
    failures: int = 0
    disabled_until: float = 0.0
    successes: int = 0


class MirrorManager:
    """Round-robin mirror selector that parks failing mirrors in a cooldown."""

    def __init__(
        self,
        mirrors: tuple[str, ...] | list[str],
        *,
        cooldown: float = 300.0,
        clock=time.monotonic,
    ) -> None:
        unique: list[str] = []
        seen: set[str] = set()
        for mirror in mirrors:
            if mirror not in seen:
                seen.add(mirror)
                unique.append(mirror)
        if not unique:
            raise ValueError("at least one mirror is required")
        self._states = [MirrorState(url=url) for url in unique]
        self._cooldown = float(cooldown)
        self._clock = clock
        self._cursor = 0
        self._lock = threading.Lock()

    def available(self) -> list[str]:
        with self._lock:
            now = self._clock()
            return [state.url for state in self._states if state.disabled_until <= now]

    def next(self, exclude: set[str] | None = None) -> str:
        excluded = exclude or set()
        with self._lock:
            now = self._clock()
            count = len(self._states)
            for offset in range(count):
                index = (self._cursor + offset) % count
                state = self._states[index]
                if state.disabled_until > now or state.url in excluded:
                    continue
                self._cursor = (index + 1) % count
                return state.url
            wait = min(
                (max(0.0, state.disabled_until - now) for state in self._states),
                default=0.0,
            )
            raise AllMirrorsUnavailable(
                f"no sci-hub mirror available; retry in {wait:.0f}s"
            )

    def mark_success(self, url: str) -> None:
        with self._lock:
            for state in self._states:
                if state.url == url:
                    state.failures = 0
                    state.disabled_until = 0.0
                    state.successes += 1
                    return

    def mark_failure(self, url: str, retry_after: float | None = None) -> None:
        with self._lock:
            now = self._clock()
            delay = (
                retry_after
                if retry_after is not None and retry_after > 0
                else self._cooldown
            )
            for state in self._states:
                if state.url == url:
                    state.failures += 1
                    state.disabled_until = now + delay
                    return

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [
                {
                    "url": state.url,
                    "failures": state.failures,
                    "disabled_until": state.disabled_until,
                    "successes": state.successes,
                }
                for state in self._states
            ]
