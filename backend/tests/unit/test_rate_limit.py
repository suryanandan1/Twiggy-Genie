"""In-memory sliding-window rate limiter."""

import threading

import pytest

from app.core.rate_limit import RateLimiters, RateLimitExceededError, SlidingWindowLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_the_limit_then_refuses_with_retry_after() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(3, 60, clock=clock)
    for _ in range(3):
        limiter.hit("ip")
    with pytest.raises(RateLimitExceededError) as caught:
        limiter.hit("ip")
    assert caught.value.status_code == 429
    assert caught.value.retry_after_seconds == 60
    assert caught.value.headers == {"Retry-After": "60"}


def test_window_slides() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(2, 60, clock=clock)
    limiter.hit("ip")
    clock.now += 30
    limiter.hit("ip")
    with pytest.raises(RateLimitExceededError) as caught:
        limiter.hit("ip")
    assert caught.value.retry_after_seconds == 30
    clock.now += 30  # the first hit leaves the window
    limiter.hit("ip")


def test_keys_are_independent() -> None:
    limiter = SlidingWindowLimiter(1, 60, clock=FakeClock())
    limiter.hit("a")
    limiter.hit("b")
    with pytest.raises(RateLimitExceededError):
        limiter.hit("a")


def test_check_does_not_record_and_record_does_not_check() -> None:
    limiter = SlidingWindowLimiter(2, 60, clock=FakeClock())
    for _ in range(5):
        limiter.check("k")
    limiter.record("k")
    limiter.record("k")
    limiter.record("k")  # over the limit, but record never raises
    with pytest.raises(RateLimitExceededError):
        limiter.check("k")
    limiter.reset("k")
    limiter.check("k")


def test_memory_is_capped() -> None:
    limiter = SlidingWindowLimiter(1, 60, clock=FakeClock(), max_keys=3)
    for key in "abcd":
        limiter.hit(key)
    limiter.hit("a")  # "a" was forgotten when "d" arrived


def test_counts_are_exact_under_concurrency() -> None:
    limiter = SlidingWindowLimiter(100, 60)
    refused = []

    def worker() -> None:
        for _ in range(30):
            try:
                limiter.hit("ip")
            except RateLimitExceededError:
                refused.append(1)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(refused) == 150 - 100


@pytest.mark.parametrize(("limit", "window"), [(0, 60), (1, 0), (-1, 60)])
def test_invalid_configuration_is_refused(limit: int, window: float) -> None:
    with pytest.raises(ValueError):
        SlidingWindowLimiter(limit, window)


def test_limiters_follow_the_settings(make_settings) -> None:  # type: ignore[no-untyped-def]
    limiters = RateLimiters.from_settings(
        make_settings(eval_tokens_per_minute=7, login_failures_per_account=2)
    )
    assert limiters.eval_tokens.limit == 7
    assert limiters.eval_tokens.window == 60
    assert limiters.login_failures.limit == 2
    assert limiters.login_failures.window == 900
