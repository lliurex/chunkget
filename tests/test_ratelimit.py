from chunkget import config
from chunkget.ratelimit import RateLimiter

MIB = 1024 * 1024


def test_capacity_is_one_burst_window_of_the_rate():
    assert RateLimiter(1000).capacity == 1000 * config.RATE_BURST_SECONDS


def test_capacity_follows_a_custom_burst_window():
    assert RateLimiter(1000, burst_seconds=0.05).capacity == 50
    assert RateLimiter(1000, burst_seconds=2).capacity == 2000


def test_capacity_is_at_least_one_byte():
    assert RateLimiter(1, burst_seconds=0.05).capacity == 1


def test_max_read_with_one_byte_per_second_reads_byte_by_byte():
    assert RateLimiter(1).max_read(MIB) == 1


def test_max_read_is_capped_by_the_capacity():
    assert RateLimiter(1000, burst_seconds=1).max_read(5000) == 1000


def test_max_read_does_not_reduce_a_smaller_request():
    assert RateLimiter(1000, burst_seconds=1).max_read(300) == 300


def test_max_read_does_not_cut_reads_with_a_huge_rate():
    limiter = RateLimiter(999999999 * MIB)
    assert limiter.max_read(MIB) == MIB


def test_creating_the_limiter_does_not_sleep_or_need_the_real_clock():
    calls = []
    RateLimiter(1000, clock=lambda: 0.0, sleep=calls.append)
    assert calls == []
