import pytest
from conftest import FakeClock

from sci_hub_mcp.errors import NotFoundError, RetryableError
from sci_hub_mcp.rate_limit import RateLimiter, retry_with_backoff


class FlakyFn:
    def __init__(self, failures, result="ok", error=None):
        self.failures = failures
        self.result = result
        self.error = error
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error if self.error is not None else RetryableError("boom")
        return self.result


def test_throttle_timing():
    clock = FakeClock()
    limiter = RateLimiter(1.0, clock=clock.monotonic, sleep=clock.sleep)
    limiter.acquire()
    limiter.acquire()
    limiter.acquire()
    assert clock.t == 2.0


def test_zero_interval_is_free():
    clock = FakeClock()
    limiter = RateLimiter(0.0, clock=clock.monotonic, sleep=clock.sleep)
    for _ in range(5):
        limiter.acquire()
    assert clock.t == 0.0


def test_backoff_schedule():
    clock = FakeClock()
    fn = FlakyFn(3)
    result = retry_with_backoff(
        fn,
        retries=3,
        base=1.0,
        max_delay=10.0,
        jitter=lambda: 0.5,
        sleep=clock.sleep,
    )
    assert result == "ok"
    assert fn.calls == 4
    assert clock.t == 3.5


def test_retry_after_wins_over_exponential():
    clock = FakeClock()
    fn = FlakyFn(1, error=RetryableError("slow", retry_after=7.0))
    result = retry_with_backoff(
        fn,
        retries=1,
        base=1.0,
        max_delay=10.0,
        jitter=lambda: 0.0,
        sleep=clock.sleep,
    )
    assert result == "ok"
    assert clock.t == 7.0


def test_retry_after_is_capped():
    clock = FakeClock()
    fn = FlakyFn(1, error=RetryableError("slow", retry_after=99.0))
    retry_with_backoff(
        fn,
        retries=1,
        base=1.0,
        max_delay=10.0,
        jitter=lambda: 0.0,
        sleep=clock.sleep,
    )
    assert clock.t == 10.0


def test_retries_exhausted():
    clock = FakeClock()
    fn = FlakyFn(99)
    with pytest.raises(RetryableError):
        retry_with_backoff(fn, retries=2, sleep=clock.sleep)
    assert fn.calls == 3


def test_non_retryable_is_immediate():
    clock = FakeClock()
    fn = FlakyFn(3, error=NotFoundError("gone"))
    with pytest.raises(NotFoundError):
        retry_with_backoff(fn, retries=3, sleep=clock.sleep)
    assert fn.calls == 1
    assert clock.t == 0.0
