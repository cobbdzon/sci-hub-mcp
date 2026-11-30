import pytest
from conftest import MIRROR_A, MIRROR_B, MIRROR_C, FakeClock

from sci_hub_mcp.errors import AllMirrorsUnavailable
from sci_hub_mcp.mirrors import MirrorManager


def make_manager(clock, cooldown=100.0):
    return MirrorManager(
        (MIRROR_A, MIRROR_B, MIRROR_C), cooldown=cooldown, clock=clock.monotonic
    )


def test_round_robin():
    manager = make_manager(FakeClock())
    assert [manager.next() for _ in range(4)] == [
        MIRROR_A,
        MIRROR_B,
        MIRROR_C,
        MIRROR_A,
    ]


def test_failure_skips_mirror():
    clock = FakeClock()
    manager = make_manager(clock)
    manager.mark_failure(MIRROR_A)
    selected = [manager.next() for _ in range(3)]
    assert selected == [MIRROR_B, MIRROR_C, MIRROR_B]
    assert MIRROR_A not in selected


def test_cooldown_expires():
    clock = FakeClock()
    manager = make_manager(clock)
    manager.mark_failure(MIRROR_A)
    clock.t = 101.0
    assert manager.available() == [MIRROR_A, MIRROR_B, MIRROR_C]
    assert MIRROR_A in {manager.next() for _ in range(5)}


def test_retry_after_respected():
    clock = FakeClock()
    manager = make_manager(clock)
    manager.mark_failure(MIRROR_A, retry_after=5.0)
    clock.t = 4.0
    assert MIRROR_A not in manager.available()
    clock.t = 5.0
    assert MIRROR_A in manager.available()


def test_success_clears_state():
    clock = FakeClock()
    manager = make_manager(clock)
    manager.mark_failure(MIRROR_A, retry_after=50.0)
    manager.mark_success(MIRROR_A)
    assert MIRROR_A in manager.available()
    state = next(s for s in manager.snapshot() if s["url"] == MIRROR_A)
    assert state["failures"] == 0
    assert state["disabled_until"] == 0.0
    assert state["successes"] == 1


def test_everything_disabled_raises():
    clock = FakeClock()
    manager = make_manager(clock)
    for url in (MIRROR_A, MIRROR_B, MIRROR_C):
        manager.mark_failure(url)
    with pytest.raises(AllMirrorsUnavailable, match="retry in"):
        manager.next()


def test_exclusions():
    manager = make_manager(FakeClock())
    assert manager.next(exclude={MIRROR_A}) == MIRROR_B
    with pytest.raises(AllMirrorsUnavailable):
        manager.next(exclude={MIRROR_A, MIRROR_B, MIRROR_C})


def test_duplicates_collapse():
    manager = MirrorManager([MIRROR_A, MIRROR_A, MIRROR_B])
    assert manager.available() == [MIRROR_A, MIRROR_B]


def test_empty_list_rejected():
    with pytest.raises(ValueError):
        MirrorManager([])
